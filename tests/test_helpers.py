import sqlite3
from collections import UserDict
from contextlib import closing
from datetime import date

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableView

from qtdatatable import BadgeStyle, Column, ColumnConfig, DataTable, TableColumn, rows_from_cursor


def test_builder_edit_filter_and_search_options(qtbot):
    table = DataTable(
        columns=[
            Column("id").no_search().no_filter().editable(False),
            Column("units").integer().editable().validate(lambda v: "Negative" if v < 0 else None),
        ],
        data=[["secret", 7]],
        editable=True,
    )
    qtbot.addWidget(table)
    model = table.findChild(QTableView).model()
    assert not model.flags(model.index(0, 0)) & Qt.ItemFlag.ItemIsEditable
    with qtbot.waitSignal(table.edit_rejected) as rejected:
        assert not model.setData(model.index(0, 1), "-2")
    assert rejected.args == [1, "units", "Negative"]
    with pytest.raises(ValueError, match="not filterable"):
        table.set_filter("id", "secret")
    table.search("secret")
    assert table.row_count(visible=True) == 0


def test_cell_and_column_helpers_read_only_requested_fields(qtbot, monkeypatch):
    table = DataTable(
        columns=["id", Column("price").currency(symbol="$").hide(), "active"],
        row_key="id",
        data=[
            {"id": "a", "price": 30, "active": True, "metadata": []},
            {"id": "b", "price": 10, "active": True},
            {"id": "c", "active": 1},
        ],
    )
    qtbot.addWidget(table)
    monkeypatch.setattr(table._model, "snapshot", lambda row: pytest.fail("Copied an entire row"))
    table.sort_by("price")
    table.set_filter("active", True)
    assert table.has_row("c") and not table.has_row("unknown")
    assert table.get_cell("c", "price") is None
    assert table.get_cell("a", "price", formatted=True) == "$30.00"
    assert table.get_column_values("price") == [30, 10, None]
    assert table.get_column_values("price", "visible", formatted=True) == ["$10.00", "$30.00"]
    assert table.find_row_ids("active", True, scope="visible") == ["b", "a"]
    assert table.find_row_ids("active", 1) == ["c"]
    assert table.find_row_ids("price", None) == ["c"]
    assert table.find_row_ids("price", "$3", mode="contains") == ["a"]
    assert table.get_row_ids("visible") == ["b", "a"]
    with qtbot.waitSignal(table.data_changed) as event:
        table.set_cell("a", "price", 1)
    assert event.args == ["a", "price", 30, 1]
    assert table.get_row_ids("visible") == ["a", "b"]
    assert table.get_cell("a", "price") == 1
    with pytest.raises(ValueError, match="immutable"):
        table.set_cell("a", "id", "other")
    with pytest.raises(KeyError):
        table.set_cell("a", "metadata", 10)
    with pytest.raises(KeyError):
        table.get_cell("unknown", "price")
    with pytest.raises(KeyError):
        table.get_column_values("unknown")
    with pytest.raises(ValueError, match="scope"):
        table.get_column_values("price", "bad")
    with pytest.raises(ValueError, match="mode"):
        table.find_row_ids("price", 1, mode="bad")


def test_clear_search_and_filters_cancels_pending_text_and_keeps_sort(qtbot):
    table = DataTable(columns=["name"], data=[["Zoe"], ["Alice"]], filterable=True)
    qtbot.addWidget(table)
    table.sort_by("name")
    table.search("Zoe")
    table.set_filter("name", "Alice")
    assert table.row_count(visible=True) == 0
    table._search_input.setText("alice")
    assert table._search_timer.isActive()
    table.clear_search_and_filters()
    assert not table._search_timer.isActive()
    assert table._search_input.text() == table._filter_input.text() == ""
    assert table.get_row_ids("visible") == [2, 1]


def test_column_helpers_work_with_existing_definitions(qtbot):
    title_column = TableColumn(key="customer", title="Customer", width=220, align="right")
    builder = Column("note").title("Note").width(135).align("center").no_sort().hide().text()
    assert title_column == ColumnConfig("customer", "Customer", width=220, alignment="right")
    table = DataTable(
        columns=[title_column, builder, "city", {"key": "job_id", "align": "left"}],
        data=[{"job_id": 42, "customer": "Afon", "note": "Open", "city": "Cardiff"}],
        row_key="job_id",
    )
    qtbot.addWidget(table)
    builder.title("Changed after construction")
    view = table.findChild(QTableView)
    model = view.model()
    assert model.headerData(0, Qt.Orientation.Horizontal) == "Customer"
    assert model.headerData(1, Qt.Orientation.Horizontal) == "Note"
    assert view.columnWidth(0) == 220
    assert view.isColumnHidden(1)
    table.show_column("note")
    assert view.columnWidth(1) == 135
    assert table.get_row(42)["city"] == "Cardiff"


def test_column_type_and_format_helpers(qtbot):
    table = DataTable(
        columns=[
            Column("units").number(",.1f"),
            Column("amount").currency(symbol="$", format=".1f"),
            Column("ratio").percentage(format=".1%", percentage_input="points"),
            Column("flag").boolean(),
            Column("display").fmt(str.upper),
            TableColumn("date", type="date", date_format="%d/%m/%Y"),
            Column("later").date("%d/%m/%Y").text(),
        ],
        data=[[1234.125, 1.25, 10, True, "hello", date(2026, 11, 17), "plain"]],
    )
    qtbot.addWidget(table)
    model = table.findChild(QTableView).model()
    assert [model.index(0, i).data() for i in range(7)] == [
        "1,234.1",
        "$1.2",
        "10.0%",
        "Yes",
        "HELLO",
        "17/11/2026",
        "plain",
    ]
    config = TableColumn("status", type="badge", badge_colors={"Open": ("#abcdef", "#123456")})
    assert config.badges["open"] == BadgeStyle(background="#abcdef", dark_background="#123456")


@pytest.mark.parametrize(
    "definition, error, message",
    [
        (Column("customer").width(0), ValueError, "min_width"),
        (Column("customer").align("middle"), ValueError, "alignment"),
        ({"key": "customer", "align": "left", "alignment": "right"}, TypeError, "only one"),
        ({"key": "status", "type": "progress"}, ValueError, "unknown column type"),
        ({"key": "status", "metadata": {}}, TypeError, "metadata"),
    ],
)
def test_column_helpers_share_validation(qtbot, definition, error, message):
    with pytest.raises(error, match=message):
        DataTable(columns=[definition])
    with pytest.raises(ValueError, match="Duplicate column key"):
        DataTable(columns=["customer", Column("customer")])


def test_tablecolumn_reports_untranslated_legacy_options():
    with pytest.raises(TypeError, match="progress_max"):
        TableColumn("progress", title="Progress", width=220, progress_max=20)


@pytest.mark.parametrize("row_factory", [None, sqlite3.Row])
def test_rows_from_sqlite_cursor_preserves_values_and_cursor_ownership(row_factory):
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.row_factory = row_factory
        with closing(connection.cursor()) as cursor:
            cursor.execute("SELECT 42 AS job_id, ? AS payload, NULL AS notes", (b"\x12",))
            rows = rows_from_cursor(cursor)
            assert rows == [{"job_id": 42, "payload": b"\x12", "notes": None}]
            assert type(rows[0]) is dict
            assert rows_from_cursor(cursor) == []
            cursor.execute("SELECT 1 AS job_id WHERE 0")
            assert rows_from_cursor(cursor) == []


def test_mapping_rows_keep_their_own_keys_and_values():
    class Cursor:
        description = [("query_alias",)]

        def fetchall(self):
            return [UserDict(job_id=42, date=date(2026, 11, 17))]

    rows = rows_from_cursor(Cursor())
    assert rows == [{"job_id": 42, "date": date(2026, 11, 17)}]
    assert type(rows[0]) is dict


@pytest.mark.parametrize("row_factory", [None, sqlite3.Row])
def test_cursor_validates_metadata_even_for_zero_rows(row_factory):
    with closing(sqlite3.connect(":memory:")) as connection:
        connection.row_factory = row_factory
        with closing(connection.cursor()) as cursor:
            with pytest.raises(ValueError, match="no result metadata"):
                rows_from_cursor(cursor)
            cursor.execute("SELECT 1 AS job_id, 2 AS job_id WHERE 0")
            with pytest.raises(ValueError, match="Duplicate result column names"):
                rows_from_cursor(cursor)


@pytest.mark.parametrize("row", [(42,), (42, "Afon", "extra")])
def test_cursor_rejects_positional_rows_with_wrong_width(row):
    class Cursor:
        description = [("job_id",), ("customer",)]

        def fetchall(self):
            return [row]

    with pytest.raises(ValueError, match=rf"Result row 1: expected 2 values, got {len(row)}"):
        rows_from_cursor(Cursor())
