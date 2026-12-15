import csv
import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from threading import Event, get_ident

import pytest

from qtdatatable import (
    Column,
    DataTable,
    Filter,
    FilterGroup,
    LoadConflictError,
    PageController,
    PageRequest,
    SQLiteSource,
    iter_matching,
    iter_rows_from_cursor,
    rows_from_polars,
)


@pytest.fixture
def factory(tmp_path):
    path = tmp_path / "test.db"
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE job(id INTEGER PRIMARY KEY, name TEXT, price INTEGER, due_date TEXT)"
        )
        db.executemany(
            "INSERT INTO job VALUES (?,?,?,?)",
            [(i, "Straße" if i < 8 else "O'Brien", i % 3, None) for i in range(1, 10)],
        )

    def connect():
        return sqlite3.connect(path)

    return connect


def test_cursor_batches(factory):
    with closing(factory()) as db, closing(db.cursor()) as cursor:
        cursor.execute("SELECT id,name FROM job")
        assert len(list(iter_rows_from_cursor(cursor, 2))) == 9
        cursor.execute("SELECT 1 AS x, 2 AS x")
        with pytest.raises(ValueError, match="Duplicate"):
            list(iter_rows_from_cursor(cursor))
        with pytest.raises(ValueError, match="batch_size"):
            list(iter_rows_from_cursor(cursor, False))


def test_sql_refresh_and_conversion(qtbot, factory):
    threads = []

    def connect():
        threads.append(get_ident())
        return factory()

    t = DataTable.from_query(
        connect,
        "SELECT * FROM job WHERE id > ?",
        (5,),
        exclude=["id"],
        row_key="id",
        converters={"price": Decimal},
        overrides={"price": Column("price").currency()},
    )
    qtbot.addWidget(t)
    assert t._columns[-1].title == "Due date"
    assert t.get_row_ids() == [6, 7, 8, 9]
    assert type(t.get_cell(6, "price")) is Decimal
    t.update_row(6, {"name": "local"})
    with pytest.raises(LoadConflictError):
        t.refresh()
    with qtbot.waitSignal(t.load_completed):
        t.refresh(conflict_policy="replace")
    assert t.get_cell(6, "name") == "Straße"
    with qtbot.waitSignal(t.load_completed):
        t.load_sql(connect, "SELECT * FROM job WHERE name=:customer", {"customer": "O'Brien"})
    assert t.get_row_ids() == [8, 9]
    assert get_ident() not in threads
    errors = []
    t.load_sql(connect, "SELECT * FROM absent", on_error=errors.append)
    qtbot.waitUntil(lambda: len(errors) == 1)
    assert t.get_row_ids() == [8, 9]


def test_page_translation_and_binding(factory):
    source = SQLiteSource(
        factory,
        "job",
        {"key": "id", "title": "name", "price": "price", "date": "due_date"},
        row_key="key",
    )
    request = PageRequest(
        size=2,
        sort=(("price", False),),
        search="STRASSE",
        filters=(
            FilterGroup(
                "and",
                [
                    Filter("date", "null", True),
                    Filter("price", "range", 0, 2),
                    Filter("price", "in", [1, 2]),
                ],
            ),
        ),
        totals=("price",),
    )
    page = source.fetch_page(request, Event())
    assert page.count == 5 and page.totals == {"price": 7}
    assert [row["key"] for row in iter_matching(source, request, Event())] == [2, 5, 1, 4, 7]
    assert source.fetch_page(PageRequest(search="O'Brien"), Event()).count == 2
    assert source.fetch_page(PageRequest(search="%"), Event()).count == 0
    with pytest.raises(KeyError):
        source.fetch_page(PageRequest(sort=(("missing", True),)), Event())


def test_page_cache_and_stream_export(factory, qtbot, tmp_path):
    table = DataTable(columns=["id", "name"], row_key="id")
    qtbot.addWidget(table)
    source = SQLiteSource(factory, "job", {"id": "id", "name": "name"}, row_key="id")
    pages = PageController(table, source, page_size=2, cache_pages=2)
    for i in (0, 1, 0, 2):
        with qtbot.waitSignal(pages.page_changed):
            pages.go_to(i)
        assert table.get_row_ids() == [1 + 2 * i, 2 + 2 * i]
        table.select_row(1 + 2 * i)
    assert list(pages._cache) == [0, 2]
    for scope, n in [("page", 2), ("matching", 9), ("selected", 1)]:
        path = tmp_path / f"{scope}.csv"
        with qtbot.waitSignal(pages.export_finished) as done:
            pages.export_csv(path, scope=scope)
        assert done.args == [None]
        with path.open(newline="") as handle:
            assert len(list(csv.reader(handle))) == 1 + n
    table.set_cell(5, "name", "test")
    with pytest.raises(ValueError, match="pending"):
        pages.refresh()


def test_polars_adapter():
    class Frame:
        def iter_rows(self, *, named):
            assert named
            yield {"x": None}

    assert list(rows_from_polars(Frame())) == [{"x": None}]


def test_optional_frames():
    from qtdatatable import rows_from_pandas

    pd = pytest.importorskip("pandas")
    pl = pytest.importorskip("polars")
    frame = pd.DataFrame(
        {"n": pd.array([1, None], dtype="Int64"), "d": [pd.Timestamp("2026-01-01"), pd.NaT]}
    )
    rows = list(rows_from_pandas(frame))
    assert type(rows[0]["n"]) is int and rows[1] == {"n": None, "d": None}
    assert list(rows_from_polars(pl.DataFrame({"n": [1, None]}))) == [{"n": 1}, {"n": None}]


def test_invoice_transaction_and_version_conflict(qtbot, tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from examples.sqlite_invoices import register, save

    path = tmp_path / "invoices.db"
    widget = register(path)
    qtbot.addWidget(widget)
    widget.update_rows({101: {"amount": Decimal("456.78")}, 102: {"status": "Due"}})
    assert save(widget, path)
    assert not widget.has_changes()
    assert widget.get_row(101)["version"] == 2
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("UPDATE invoice SET version=3 WHERE id=102")
    widget.update_rows({101: {"amount": Decimal("20")}, 102: {"status": "Paid"}})
    assert not save(widget, path)
    assert len(widget.get_updated_rows()) == 2
    with closing(sqlite3.connect(path)) as db:
        assert db.execute("SELECT amount FROM invoice WHERE id=101").fetchone() == ("456.78",)


def test_sqlalchemy_adapter(qtbot, tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    sqlalchemy = pytest.importorskip("sqlalchemy")
    from examples.page_sources import sqlalchemy_source
    from examples.sqlite_invoices import register

    path = tmp_path / "invoices.db"
    t = register(path)
    qtbot.addWidget(t)
    engine = sqlalchemy.create_engine(f"sqlite:///{path}")
    try:
        source = sqlalchemy_source(engine)
        assert source.fetch_page(PageRequest(), Event()).count == 3
    finally:
        engine.dispose()


def test_cancel_full_export_and_pending_page(qtbot, tmp_path):
    from concurrent.futures import CancelledError

    from qtdatatable import Page

    entered = Event()

    class Slow:
        def fetch_page(self, request, cancelled):
            entered.set()
            assert cancelled.wait(3)
            return Page([{"id": 1}], 1, {})

    table = DataTable(columns=["id"], row_key="id", data=[{"id": 2}])
    qtbot.addWidget(table)
    pages = PageController(table, Slow())
    worker = pages.go_to(0)
    assert entered.wait(3)
    pages.cancel()
    worker.join(3)
    assert not worker.is_alive() and table.get_row_ids() == [2]
    entered.clear()
    path = tmp_path / "export.csv"
    path.write_text("original")
    with qtbot.waitSignal(pages.export_finished) as done:
        pages.export_csv(path, scope="matching")
        assert entered.wait(3)
        pages.cancel_export()
    assert isinstance(done.args[0], CancelledError)
    assert path.read_text() == "original"


def test_rest_and_repository_examples(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1]))
    from examples.page_sources import RepositorySource, RestSource

    class Service:
        def post(self, url, json, timeout):
            assert json["filters"][0]["key"] == "id" and json["size"] == 1
            return self

        def raise_for_status(self):
            pass

        def json(self):
            return {"rows": [{"id": 7}], "count": 1}

    request = PageRequest(size=1, filters=(Filter("id", "exact", 7),))
    api = RestSource(Service(), "https://example.invalid/search")
    repository = RepositorySource(lambda request, cancelled: ([{"id": 7}], 1, {}))
    assert api.fetch_page(request, Event()) == repository.fetch_page(request, Event())
