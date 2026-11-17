from concurrent.futures import ThreadPoolExecutor
from threading import Event, get_ident

import pytest
from PySide6.QtCore import QCoreApplication, QEvent
from PySide6.QtWidgets import QLabel, QTableView, QWidget
from shiboken6 import delete, isValid

from qtdatatable import DataTable

BASE_ROWS = [{"job_id": 1, "customer": "Original"}]
NEW_ROWS = [{"job_id": 2, "customer": "Replacement"}]


@pytest.fixture
def table(qtbot):
    table = DataTable(columns=["customer"], row_key="job_id", data=BASE_ROWS, show_row_count=True)
    qtbot.addWidget(table)
    table.show()
    return table


def footer_shows(table, text):
    return any(label.isVisible() and label.text() == text for label in table.findChildren(QLabel))


def join_worker(worker):
    worker.join(timeout=5)
    assert not worker.is_alive()


def test_loading_api_enforces_gui_thread(table):
    with ThreadPoolExecutor(max_workers=1) as pool:
        load = pool.submit(table.load_async, lambda: NEW_ROWS)
        cancel = pool.submit(table.cancel_load)
        for future in (load, cancel):
            with pytest.raises(RuntimeError, match="GUI thread"):
                future.result(timeout=5)


def test_async_fetch_and_iteration_run_on_worker_and_set_data_runs_on_gui(qtbot):
    gui_thread = get_ident()
    applied = []

    class RecordingTable(DataTable):
        def set_data(self, data):
            applied.append(get_ident())
            super().set_data(data)

    table = RecordingTable(columns=["customer"], row_key="job_id", data=BASE_ROWS)
    qtbot.addWidget(table)
    threads = []
    callbacks = []

    def fetch():
        threads.append(get_ident())

        def rows():
            threads.append(get_ident())
            yield from NEW_ROWS

        return rows()

    def success(rows):
        callbacks.append((get_ident(), rows, table.get_row_ids()))

    worker = table.load_async(fetch, on_success=success)
    join_worker(worker)
    assert threads == [worker.ident, worker.ident]
    assert worker.ident != gui_thread
    assert table.get_data() == BASE_ROWS
    assert applied == callbacks == []
    qtbot.waitUntil(lambda: bool(callbacks))
    assert applied == [gui_thread]
    assert callbacks == [(gui_thread, NEW_ROWS, [2])]
    callbacks[0][1][0]["customer"] = "Changed by callback"
    assert table.get_data() == NEW_ROWS


@pytest.mark.parametrize("clear_on_error", [False, True])
@pytest.mark.parametrize("failure", ["fetch", "iteration", "duplicate", "bad_container"])
def test_async_errors_use_gui_callback_and_apply_clear_policy(
    qtbot, table, failure, clear_on_error
):
    callbacks = []
    original = RuntimeError("Database unavailable")

    def lazy_rows():
        yield from NEW_ROWS
        raise original

    def fetch():
        match failure:
            case "fetch":
                raise original
            case "iteration":
                return lazy_rows()
            case "duplicate":
                return [*NEW_ROWS, *NEW_ROWS]
            case _:
                return {}

    def on_error(error):
        callbacks.append((get_ident(), error))

    worker = table.load_async(
        fetch, on_success=callbacks.append, on_error=on_error, clear_on_error=clear_on_error
    )
    join_worker(worker)
    assert footer_shows(table, "Loading records…")
    assert table.get_data() == BASE_ROWS
    qtbot.waitUntil(lambda: bool(callbacks))
    ((thread_id, error),) = callbacks
    assert thread_id == get_ident()
    assert footer_shows(table, str(error))
    if failure == "duplicate":
        assert isinstance(error, ValueError)
        assert "Duplicate row ID" in str(error)
    elif failure == "bad_container":
        assert isinstance(error, TypeError)
        assert "iterable of rows" in str(error)
    else:
        assert error is original
    assert table.get_data() == ([] if clear_on_error else BASE_ROWS)

    table.load_async(lambda: NEW_ROWS)
    qtbot.waitUntil(lambda: footer_shows(table, "1 of 1 rows"))
    assert table.get_data() == NEW_ROWS


@pytest.mark.parametrize("stale_fails", [False, True])
def test_new_load_wins_while_previous_fetch_is_blocked(qtbot, table, stale_fails):
    entered, release = Event(), Event()
    stale_callbacks = []

    def fetch_old():
        entered.set()
        assert release.wait(5)
        if stale_fails:
            raise RuntimeError("Stale failure")
        return BASE_ROWS

    old = table.load_async(
        fetch_old,
        on_success=stale_callbacks.append,
        on_error=stale_callbacks.append,
        clear_on_error=True,
    )
    try:
        assert entered.wait(5)
        newest = table.load_async(lambda: NEW_ROWS)
        join_worker(newest)
        qtbot.waitUntil(lambda: table.get_data() == NEW_ROWS)
        assert old.is_alive()
    finally:
        release.set()
        join_worker(old)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)
    assert table.get_data() == NEW_ROWS
    assert footer_shows(table, "1 of 1 rows")
    assert not stale_callbacks


@pytest.mark.parametrize("operation", ["cancel", "replace", "invalid_replace", "clear", "reload"])
@pytest.mark.parametrize("stale_fails", [False, True])
def test_invalidation_discards_a_result_already_queued(qtbot, table, operation, stale_fails):
    calls = []

    def fetch():
        if stale_fails:
            raise RuntimeError("Queued failure")
        return NEW_ROWS

    worker = table.load_async(
        fetch, on_success=calls.append, on_error=calls.append, clear_on_error=True
    )
    join_worker(worker)
    expected = BASE_ROWS
    match operation:
        case "cancel":
            table.cancel_load()
        case "replace":
            expected = [{"job_id": 3, "customer": "Manual update"}]
            table.set_data(expected)
        case "invalid_replace":
            with pytest.raises(ValueError, match="Missing row ID"):
                table.set_data([{"customer": "Missing key"}])
        case "clear":
            expected = []
            table.clear()
        case "reload":
            latest = table.load_async(lambda: BASE_ROWS, on_success=calls.append)
            join_worker(latest)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)
    assert table.get_data() == expected
    assert footer_shows(table, "1 of 1 rows" if expected else "No records")
    assert calls == ([BASE_ROWS] if operation == "reload" else [])


def test_new_load_started_during_model_reset_keeps_its_status(qtbot, table):
    model = table.findChild(QTableView).model()
    workers, stale_calls = [], []

    def load_next():
        model.modelReset.disconnect(load_next)
        workers.append(table.load_async(lambda: BASE_ROWS))
        assert footer_shows(table, "Loading records…")

    model.modelReset.connect(load_next)
    worker = table.load_async(lambda: NEW_ROWS, on_success=stale_calls.append)
    join_worker(worker)
    qtbot.waitUntil(lambda: bool(workers))
    join_worker(workers[0])
    qtbot.waitUntil(lambda: table.get_data() == BASE_ROWS)
    assert not stale_calls


def test_cancel_during_model_reset_restores_ready_status(table):
    calls = []
    table.findChild(QTableView).model().modelReset.connect(table.cancel_load)
    worker = table.load_async(lambda: NEW_ROWS, on_success=calls.append)
    join_worker(worker)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)
    assert table.get_data() == NEW_ROWS
    assert footer_shows(table, "1 of 1 rows")
    assert not calls


@pytest.mark.parametrize("destroy", [False, True])
def test_cancel_and_parent_destruction_release_lazy_worker_without_waiting(qtbot, destroy):
    parent = QWidget()
    table = DataTable(parent, columns=["customer"], row_key="job_id", data=BASE_ROWS)
    qtbot.addWidget(parent)
    entered, release, closed = Event(), Event(), Event()
    calls = []
    read_twice = []

    def fetch():
        try:
            entered.set()
            assert release.wait(5)
            yield NEW_ROWS[0]
            read_twice.append(True)
        finally:
            closed.set()

    worker = table.load_async(fetch, on_success=calls.append, on_error=calls.append)
    try:
        assert entered.wait(5)
        if destroy:
            parent.deleteLater()
            qtbot.waitUntil(lambda: not isValid(table))
        else:
            table.cancel_load()
            assert table.get_data() == BASE_ROWS
        assert worker.is_alive()
    finally:
        release.set()
        join_worker(worker)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)
    assert closed.is_set()
    assert not read_twice
    assert not calls


def test_queued_completion_is_discarded_on_widget_destruction(qtbot):
    table = DataTable(columns=["customer"], row_key="job_id")
    calls = []
    worker = table.load_async(lambda: NEW_ROWS, on_success=calls.append, on_error=calls.append)
    join_worker(worker)
    delete(table)
    QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)
    assert not calls
