from datetime import date, datetime
from threading import Event, get_ident

import pytest
from PySide6.QtCore import QCoreApplication, QEvent, QPersistentModelIndex
from PySide6.QtTest import QAbstractItemModelTester

from qtdatatable import Column, DataTable, LoadConflictError
from qtdatatable.columns import ColumnConfig
from qtdatatable.formatters import format_value


@pytest.fixture
def table(qtbot):
    widget = DataTable(
        columns=[Column("x").integer().editable()],
        row_key="id",
        data=[{"id": 1, "x": 1}, {"id": 2, "x": 2}],
    )
    qtbot.addWidget(widget)
    return widget


def deliver(worker):
    worker.join(3)
    assert not worker.is_alive()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.MetaCall)


@pytest.mark.parametrize("op", ["update", "insert", "delete", "edit"])
@pytest.mark.parametrize("fail", [False, True])
def test_local_revision_protects_queued_result(table, op, fail):
    calls = []

    def fetch():
        if fail:
            raise RuntimeError("offline")
        return [{"id": 99, "x": 10}]

    worker = table.load_async(
        fetch, on_success=calls.append, on_error=calls.append, clear_on_error=True
    )
    if op == "insert":
        table.add_row({"id": 3})
    elif op == "delete":
        table.delete_row(2)
    elif op == "edit":
        assert table._proxy.setData(table._proxy.index(1, 0), "50")
    else:
        table.update_row(1, {"x": 5})
    expected = table.get_data()
    deliver(worker)
    assert table.get_data() == expected
    assert not calls


@pytest.mark.parametrize("policy", ["report", "replace"])
def test_conflict_policy(table, policy):
    calls = []
    worker = table.load_async(
        lambda: [{"id": 3}], on_complete=calls.append, on_error=calls.append, conflict_policy=policy
    )
    table.delete_row(1)
    deliver(worker)
    if policy == "report":
        assert isinstance(calls[0], LoadConflictError)
        assert table.get_row_ids() == [2]
    else:
        assert calls == [1] and table.get_row_ids() == [3]


def test_sync_preserves_view_and_validates_first(table, qtbot):
    table.set_data({"id": i, "x": i} for i in range(100))
    table.show()
    table.sort_by("x", False)
    table.select_row(44)
    bar = table._view.verticalScrollBar()
    bar.setValue(90)
    original = table.get_data()
    with pytest.raises(ValueError, match="Duplicate"):
        table.sync_rows([{"id": 1}, {"id": 1}])
    assert table.get_data() == original
    with qtbot.assertNotEmitted(table._model.modelReset):
        table.sync_rows([{"id": 44, "x": 200}, {"id": 101, "x": 3}])
        assert table.row_count() == 101 and table.get_selected_ids() == [44]
        assert bar.value() == 90
        table.sync_rows([{"id": 44, "x": 1}], remove_missing=True)
    assert table.get_row_ids() == table.get_selected_ids() == [44]


def test_incremental_backpressure_and_cancellation(table, qtbot):
    read = []
    entered = Event()

    def stream():
        for i in range(40):
            read.append(i)
            if i == 1:
                entered.set()
            yield {"id": i}

    progress = []

    def received(n):
        progress.append(n)
        if n == 4:
            table.cancel_load()

    worker = table.load_async(
        stream, incremental=True, batch_size=2, buffer_size=1, on_progress=received
    )
    assert entered.wait(2)
    assert len(read) == 2
    qtbot.waitUntil(lambda: len(progress) == 2)
    deliver(worker)
    assert progress == [2, 4] and table.get_row_ids() == list(range(4))


def test_batch_errors_and_lightweight_completion(table, qtbot, monkeypatch):
    errors = []
    table.load_async(
        lambda: [{"id": i} for i in [3, 4, 3]],
        incremental=True,
        batch_size=2,
        on_error=errors.append,
    )
    qtbot.waitUntil(lambda: bool(errors))
    assert "Duplicate" in str(errors[0]) and table.get_row_ids() == [3, 4]
    monkeypatch.setattr(table, "get_data", lambda: pytest.fail("unneeded copy"))
    with qtbot.waitSignal(table.load_completed) as done:
        table.load_async(lambda: [{"id": i} for i in range(9)], incremental=True, batch_size=2)
    assert done.args == [9] and not table.has_changes()


def test_sorted_deletions_keep_intermediate_identity(table):
    table.set_data({"id": i, "x": i % 7} for i in range(50))
    table.sort_by("x")
    order = table._proxy._ordering
    tester = QAbstractItemModelTester(order, QAbstractItemModelTester.FailureReportingMode.Warning)
    persistent = QPersistentModelIndex(table._proxy.display_index(table._model.index(49, 0)))

    def check():
        for row in range(order.rowCount()):
            assert order.ordered_row(order.source_row(row)) == row

    order.rowsRemoved.connect(check)
    table.delete_rows(range(1, 42, 3))
    assert tester.model() == order
    assert persistent.isValid() and table._proxy.record_row_at(persistent) == table._model.position(
        49
    )
    assert table.get_column_values("x", "visible") == sorted(table.get_column_values("x"))


@pytest.mark.parametrize(
    "raw", [date(8, 1, 2), date(2020, 1, 2), datetime(2020, 1, 2, 12, 30), "unknown"]
)
def test_iso_matches_platform(raw):
    for fmt in (None, "%d %B %Y"):
        assert format_value(raw, ColumnConfig("a", type="date", format=fmt)) == (
            raw.strftime(fmt or "%Y-%m-%d") if isinstance(raw, date) else raw
        )


def test_row_copy_preserves_subclass_isolation(qtbot):
    class Value(int):
        def __new__(cls, n):
            obj = super().__new__(cls, n)
            obj.tags = []
            return obj

    value = Value(1)
    t = DataTable(columns=["x"], row_key="key", data=[{"key": value, "x": value, "meta": [{}]}])
    qtbot.addWidget(t)
    value.tags.append(3)
    snapshot = t.get_row(1)
    assert snapshot["x"].tags == []
    snapshot["x"].tags.append(4)
    snapshot["meta"][0]["k"] = 1
    assert t.get_row(1)["meta"] == [{}] and not t.get_row_ids()[0].tags


def test_search_snapshot_and_disabled_cache(qtbot):
    table = DataTable(
        columns=[Column("x").currency(), Column("y").no_search(), "z"],
        search_columns=["x", "y"],
        search_cache_bytes=0,
        data=[[5, "named", "named"], [6, "named", "named"]],
    )
    qtbot.addWidget(table)
    table.search("named")
    assert table.row_count(True) == 0 and not table._proxy._search_cache
    deliver(table.search_async("£5.00"))
    assert table.get_row_ids("visible") == [1]
    worker = table.search_async("£6.00")
    table.set_cell(1, "x", 7)
    deliver(worker)
    assert table.row_count(True) == 0
    worker = table.search_async("£7.00")
    table.cancel_search()
    deliver(worker)
    assert table.row_count(True) == 0


def test_formatted_cache_context_and_worker_preparation(qtbot, monkeypatch):
    from qtdatatable import proxy

    threads = []

    class Meta:
        def __deepcopy__(self, memo):
            threads.append(get_ident())
            return self

    t = DataTable(columns=[Column("status").badge(), Column("d").date("%B")], row_key="id")
    qtbot.addWidget(t)
    worker = t.load_async(
        lambda: [{"id": 1, "status": "New", "d": date(2020, 2, 1), "meta": Meta()}]
    )
    deliver(worker)
    assert threads == [worker.ident]
    t.search("no result")
    assert len(t._proxy._formatted) == 2
    t.update_row(1, {"status": "Old"})
    t.search("old")
    assert t.row_count(True) == 1
    t.delete_row(1)
    assert not t._proxy._search_cache
    monkeypatch.setattr(proxy, "setlocale", lambda category: "different")
    t.search("different")
    assert not t._proxy._formatted
    t.set_data([])
    assert not t._proxy._search_cache_bytes
