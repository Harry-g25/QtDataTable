from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from random import Random

import pytest
from PySide6.QtCore import QPersistentModelIndex, Qt
from PySide6.QtTest import QAbstractItemModelTester
from PySide6.QtWidgets import QComboBox, QLineEdit, QPushButton, QTableView

from qtdatatable import DataTable


@pytest.mark.parametrize(
    ("values", "expected", "descending"),
    [
        (
            [10, 2.5, Decimal("-1.05"), Decimal("2.25"), None, ""],
            [2, 3, 1, 0, 4, 5],
            [0, 1, 3, 2, 4, 5],
        ),
        (["Zoo", "ax", "AX", "Bee", ""], [1, 2, 3, 0, 4], [0, 3, 1, 2, 4]),
        ([True, False, False], [1, 2, 0], [0, 1, 2]),
        (
            [
                datetime(2026, 1, 2, 2, tzinfo=timezone(timedelta(hours=4))),
                date(2026, 1, 2),
                datetime(2025, 12, 31),
                None,
            ],
            [2, 0, 1, 3],
            [1, 0, 2, 3],
        ),
        (
            [1, "1", True, date(2026, 1, 1), Decimal("sNaN"), None],
            [0, 3, 2, 1, 4, 5],
            [1, 2, 3, 0, 4, 5],
        ),
    ],
)
def test_sorting(qtbot, values, expected, descending):
    table = DataTable(
        columns=[{"key": "value", "type": "currency"}],
        row_key="id",
        data=[{"id": index, "value": value} for index, value in enumerate(values)],
    )
    qtbot.addWidget(table)
    proxy = table.findChild(QTableView).model()
    tester = QAbstractItemModelTester(proxy, QAbstractItemModelTester.FailureReportingMode.Warning)
    assert tester.model() is proxy
    table.sort_by("value")
    assert [row["id"] for row in table.get_data("visible")] == expected
    table.sort_by("value", ascending=False)
    assert [row["id"] for row in table.get_data("visible")] == descending
    table.clear_sort()
    assert [row["id"] for row in table.get_data("visible")] == list(range(len(values)))


def test_header_sorting_and_disabled_columns(qtbot):
    table = DataTable(
        columns=[{"key": "a"}, {"key": "b", "sortable": False}], data=[[2, "a"], [1, "b"]]
    )
    qtbot.addWidget(table)
    table.show()
    header = table.findChild(QTableView).horizontalHeader()
    point = header.visualRect(header.model().index(0, 0)).center()
    point.setY(header.height() // 2)
    point.setX(header.sectionViewportPosition(0) + header.sectionSize(0) // 2)
    qtbot.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert table.get_data("visible")[0]["a"] == 1
    qtbot.mouseClick(header.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert table.get_data("visible")[0]["a"] == 2
    with pytest.raises(ValueError, match="not sortable"):
        table.sort_by("b")
    disabled = DataTable(columns=["a"], sortable=False, data=[[2], [1]])
    qtbot.addWidget(disabled)
    assert not disabled.findChild(QTableView).horizontalHeader().sectionsClickable()
    disabled.sort_by("a")
    assert disabled.get_data("visible")[0]["a"] == 1


def test_filters_combine_with_search_and_updates(qtbot):
    table = DataTable(
        columns=["name", "region", {"key": "note", "searchable": False, "filterable": False}],
        row_key="id",
        data=[
            {"id": 1, "name": "Straße", "region": "Wales"},
            {"id": 2, "name": "STRASSE North", "region": "England"},
            {"id": 3, "name": "Cardiff", "region": "Wales", "note": "strasse"},
        ],
        show_row_numbers=True,
    )
    qtbot.addWidget(table)
    proxy = table.findChild(QTableView).model()
    tester = QAbstractItemModelTester(proxy, QAbstractItemModelTester.FailureReportingMode.Warning)
    assert tester.model() is proxy
    table.search("strasse")
    assert table.row_count(True) == 2
    table.set_filter("region", "wale", mode="contains")
    table.set_filter("name", "Straße")
    assert table.row_count(True) == 1
    assert table.select_row(1)
    assert not table.select_row(2)
    with qtbot.waitSignal(table.selection_changed) as hidden:
        table.update_row(1, {"region": "Scotland"})
    assert hidden.args == [[], []]
    assert table.row_count(True) == 0
    assert table.row_count() == 3
    table.set_filter("name", None)
    table.clear_filters()
    assert table.row_count(True) == 2
    table.delete_row(1)
    assert table.get_data("visible")[0]["id"] == 2
    assert proxy.headerData(0, Qt.Orientation.Vertical) == 1
    table.clear_search()
    assert table.row_count(True) == 2
    with pytest.raises(ValueError, match="not filterable"):
        table.set_filter("note", "x")


def test_search_and_filter_controls(qtbot):
    table = DataTable(
        columns=["name", "region"],
        filterable=True,
        data=[["Alice", "East"], ["Bob", "East"], ["Alicia", "West"]],
    )
    qtbot.addWidget(table)
    table.show()
    search, value = table.findChildren(QLineEdit)
    assert search.isClearButtonEnabled()
    qtbot.keyClicks(search, "ali")
    qtbot.waitUntil(lambda: table.row_count(True) == 2)
    column, mode = table.findChildren(QComboBox)
    column.setCurrentIndex(1)
    mode.setCurrentIndex(1)
    value.setText("East")
    qtbot.keyClick(value, Qt.Key.Key_Return)
    assert table.row_count(True) == 1
    reset = next(
        button for button in table.findChildren(QPushButton) if button.text().startswith("Reset")
    )
    assert reset.text() == "Reset (1)"
    column.setCurrentIndex(0)
    assert value.text() == ""
    column.setCurrentIndex(1)
    assert value.text() == "East"
    search.clear()
    assert table.row_count(True) == 2
    value.clear()
    qtbot.keyClick(value, Qt.Key.Key_Return)
    assert table.row_count(True) == 3
    assert not reset.isEnabled()


def test_active_sort_and_search_reapply_after_replacement(qtbot):
    table = DataTable(columns=["name", "price"], data=[["A", 3], ["B", 11]])
    qtbot.addWidget(table)
    table.sort_by("price", ascending=False)
    table.search("new")
    table.set_data([["New 1", 2.5], ["New 2", 12.4], ["Old", 100]])
    assert [row["name"] for row in table.get_data("visible")] == ["New 2", "New 1"]
    table.set_filter("price", Decimal("12.4"))
    table.add_rows([["New 3", Decimal("12.4")], ["Other", 9]])
    assert [row["name"] for row in table.get_data("visible")] == ["New 2", "New 3"]
    table.delete_row(3)
    table.update_row(4, {"price": 2})
    assert table.get_data("visible") == [{"name": "New 3", "price": Decimal("12.4")}]


def test_sort_filter_mutation_sequence_matches_oracle(qtbot):
    random = Random(1909)
    backing = {i: {"id": i, "value": i % 3, "group": i % 2} for i in range(14)}
    table = DataTable(columns=["value", "group"], row_key="id", data=backing.values())
    qtbot.addWidget(table)
    proxy = table.findChild(QTableView).model()
    order = proxy.sourceModel()
    models = [proxy, order, order.sourceModel()]
    testers = [
        QAbstractItemModelTester(model, QAbstractItemModelTester.FailureReportingMode.Warning)
        for model in models
    ]
    for model in models:
        model.modelReset.connect(lambda: pytest.fail("Unexpected model reset"))
    direction = None
    exact = None
    query = ""
    for next_id in range(20, 140):
        operation = random.randrange(7)
        selected = random.sample(list(backing), min(len(backing), 3))
        if operation == 0 or not backing:
            row = {"id": next_id, "value": random.randrange(6), "group": random.randrange(2)}
            backing[next_id] = row
            table.add_row(row)
        elif operation == 1:
            changes = {
                ident: {"value": random.randrange(6), "group": random.randrange(2)}
                for ident in selected
            }
            table.update_rows(changes)
            for ident, fields in changes.items():
                backing[ident].update(fields)
        elif operation == 2:
            table.delete_rows(selected)
            for ident in selected:
                del backing[ident]
        elif operation == 3:
            direction = random.choice((True, False))
            table.sort_by("value", ascending=direction)
        elif operation == 4:
            table.clear_sort()
            direction = None
        elif operation == 5:
            exact = random.choice((0, 1, None))
            table.set_filter("group", exact)
        else:
            query = random.choice(("", "1", "5", "no match"))
            table.search(query)
        expected = [
            row
            for row in backing.values()
            if (exact is None or row["group"] == exact)
            and any(query in str(row[key]) for key in ("value", "group"))
        ]
        if direction is not None:
            expected.sort(key=lambda row: row["value"], reverse=not direction)
        assert table.get_row_ids("visible") == [row["id"] for row in expected]
        assert table.get_row_ids() == list(backing)
    assert len(testers) == 3


def test_persistent_indexes_track_rows_through_interleaved_removal(qtbot):
    table = DataTable(columns=["value"], data=[[5], [2], [9], [1], [3]])
    qtbot.addWidget(table)
    proxy = table.findChild(QTableView).model()
    table.sort_by("value")
    kept = QPersistentModelIndex(proxy.index(0, 0))
    removed = QPersistentModelIndex(proxy.index(1, 0))
    table.select_row(4)
    table.delete_rows([1, 2, 3])
    assert table.get_selected_ids() == [4]
    assert kept.data() == "1"
    assert not removed.isValid()
    assert table.get_row_ids("visible") == [4, 5]


def test_search_cache_keeps_column_boundaries_and_invalidates_on_changes(qtbot):
    table = DataTable(
        columns=["one", {"key": "two", "type": "boolean"}],
        data=[{"id": 1, "one": "Straße", "two": True}, {"id": 2, "one": "A\0B"}],
        row_key="id",
    )
    qtbot.addWidget(table)
    table.search("warm the cache")
    table.search("strasseyes")
    assert table.get_row_ids("visible") == []
    table.search("a\0b")
    assert table.get_row_ids("visible") == [2]
    table.search("yes")
    assert table.get_row_ids("visible") == [1]
    table.update_rows({1: {"two": False}, 2: {"two": True}})
    assert table.get_row_ids("visible") == [2]
    table.delete_row(2)
    table.add_row({"id": 2, "two": False})
    assert table.get_row_ids("visible") == []
    table.set_data([{"id": 1, "two": True}])
    assert table.get_row_ids("visible") == [1]


def test_explicit_null_and_inclusive_range_filters(qtbot):
    table = DataTable(
        columns=["value", "name"],
        data=[
            [None, "blank"],
            ["", "empty"],
            [0, "zero"],
            [False, "false"],
            [0.1, "decimal"],
            [date(2026, 1, 2), "date"],
            [datetime(2026, 1, 2, 2, tzinfo=timezone(timedelta(hours=4))), "time"],
        ],
    )
    qtbot.addWidget(table)
    table.set_null_filter("value")
    assert table.get_row_ids("visible") == [1]
    table.set_null_filter("value", is_null=False)
    assert table.get_row_ids("visible") == [2, 3, 4, 5, 6, 7]
    table.set_range_filter("value", minimum=0, maximum=Decimal("0.1"))
    assert table.get_row_ids("visible") == [3, 5]
    table.search("decimal")
    assert table.get_row_ids("visible") == [5]
    table.clear_search()
    table.set_range_filter("value", maximum=datetime(2026, 1, 1, 23))
    assert table.get_row_ids("visible") == [7]
    with pytest.raises(ValueError, match="single numeric or date/time group"):
        table.set_range_filter("value", minimum=1, maximum=date(2026, 1, 2))
    assert table.get_row_ids("visible") == [7]
    table.set_filter("value", None)
    assert table.get_row_ids("visible") == list(range(1, 8))
