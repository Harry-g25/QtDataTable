from concurrent.futures import ThreadPoolExecutor
from json import dumps, loads

import pytest
from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QMouseEvent, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QLabel,
    QMenu,
    QPushButton,
    QStyledItemDelegate,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from qtdatatable import ColumnConfig, DataTable, ThemeConfig


def test_positional_table_embeds_in_layout(qtbot):
    parent = QWidget()
    qtbot.addWidget(parent)
    layout = QVBoxLayout(parent)
    table = DataTable(parent, columns=["Name", "Age"], data=[["Alice", 30]])
    layout.addWidget(table)
    parent.show()
    view = table.findChild(QTableView)
    assert view.isVisible()
    assert view.model().headerData(0, view.horizontalHeader().orientation()) == "Name"
    assert view.model().index(0, 1).data() == "30"
    new_id = table.add_row(["Bob", 25])
    table.update_row(new_id, {"Age": 26})
    assert table.get_data() == [{"Name": "Alice", "Age": 30}, {"Name": "Bob", "Age": 26}]
    table.clear()
    assert table.row_count() == 0


def test_mapping_rows_and_column_configuration(qtbot):
    table = DataTable(
        columns=[ColumnConfig("name"), {"key": "city", "visible": False}], row_key="id"
    )
    qtbot.addWidget(table)
    assert table.row_count(visible=True) == 0
    assert table.add_rows([{"id": "A", "name": "Alice"}]) == ["A"]
    view = table.findChild(QTableView)
    assert view.isColumnHidden(1)
    table.show_column("city")
    table.set_column_width("city", 150)
    assert not view.isColumnHidden(1)
    assert view.columnWidth(1) == 150
    table.hide_column("city")
    table.set_data([{"id": "B", "city": "Cardiff"}])
    assert table.get_data("visible") == [{"id": "B", "city": "Cardiff"}]
    table.delete_row("B")
    assert table.row_count() == 0


@pytest.mark.parametrize("definitions", [[], ["A", "A"], [{"title": "Missing"}], [42]])
def test_invalid_columns(qtbot, definitions):
    with pytest.raises((TypeError, ValueError)):
        DataTable(columns=definitions)


def test_generated_ids_are_never_reused(qtbot):
    table = DataTable(columns=["A"])
    qtbot.addWidget(table)
    first = table.add_row([1])
    table.clear()
    with pytest.raises(ValueError, match="Expected"):
        table.add_row([1, 2])
    assert table.add_row([2]) != first


def test_stretch_respects_minimum_and_visibility(qtbot):
    table = DataTable(
        columns=[
            {"key": "fixed", "width": 190},
            {"key": "stretch", "min_width": 150, "stretch": True},
        ],
        data=[[1, 2]],
    )
    qtbot.addWidget(table)
    table.resize(230, 200)
    table.show()
    view = table.findChild(QTableView)
    assert view.columnWidth(1) == 150
    assert view.horizontalScrollBar().maximum() > 0
    table.resize(530, 200)
    qtbot.waitUntil(lambda: view.columnWidth(1) + 190 == view.viewport().width())
    table.hide_column("fixed")
    assert view.columnWidth(1) == view.viewport().width()
    table.set_column_width("stretch", 180)
    assert view.columnWidth(1) == 180
    with pytest.raises(ValueError):
        table.set_column_width("stretch", 140)


def test_custom_theme_updates_hover_font_and_spacing(qtbot):
    table = DataTable(columns=["one", "two"], data=[["a", "b"]], row_height=35, theme="light")
    qtbot.addWidget(table)
    table.resize(340, 190)
    table.show()
    view = table.findChild(QTableView)
    model = view.model()
    table.select_row(1)
    table.set_theme(
        ThemeConfig(
            mode="dark",
            background="#152030",
            hovered="#634433",
            selected="#735137",
            font_size=13,
            row_height=48,
        )
    )
    assert view.model() is model
    assert table.get_selected_ids() == [1]
    assert view.palette().color(QPalette.ColorRole.Base) == QColor("#152030")
    assert view.palette().color(QPalette.ColorRole.Highlight) == QColor("#735137")
    assert view.rowHeight(0) == 48
    assert view.font().pointSize() == 13
    assert view.viewport().grab().toImage().pixelColor(190, 17) == QColor("#735137")
    table.clear_selection()
    assert table.get_selected_ids() == []
    viewport = view.viewport()
    pos = QPoint(60, 17)
    event = QMouseEvent(
        QEvent.Type.MouseMove,
        QPointF(pos),
        QPointF(viewport.mapToGlobal(pos)),
        Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(viewport, event)
    assert view.viewport().grab().toImage().pixelColor(190, 17) == QColor("#634433")
    table.set_theme("auto")
    assert view.rowHeight(0) == 35


@pytest.mark.parametrize("sorted_header", [False, True])
def test_header_and_rows_resize_on_first_theme_application(qtbot, sorted_header):
    table = DataTable(columns=["Name", "Status"], data=[["Afon", "Open"]])
    qtbot.addWidget(table)
    table.resize(550, 240)
    table.show()
    if sorted_header:
        table.sort_by("Name")
    table.select_row(1)
    view = table.findChild(QTableView)
    header = view.horizontalHeader()
    sizes = []
    for font_size in (10, 20, 10):
        table.set_theme(
            ThemeConfig(mode="light", font_family=QApplication.font().family(), font_size=font_size)
        )
        QApplication.processEvents()
        assert header.font().pointSize() == view.font().pointSize() == font_size
        assert view.rowHeight(0) >= view.fontMetrics().height() + 8
        sizes.append(header.height())
        assert table.get_selected_ids() == [1]
        assert header.isSortIndicatorShown() == sorted_header
    assert sizes[0] < sizes[1]
    assert sizes[0] == sizes[2]


def test_status_distinguishes_empty_filtered_and_refresh(qtbot):
    table = DataTable(columns=["name", "city"], show_row_count=True)
    qtbot.addWidget(table)
    table.show()
    labels = table.findChildren(QLabel)

    def showing(text):
        return any(label.isVisible() and label.text() == text for label in labels)

    assert showing("No records")
    table.add_rows([["Afon", "Cardiff"], ["Meridian", "Swansea"]])
    qtbot.waitUntil(lambda: showing("2 of 2 rows"))
    table.search("Afon")
    table.set_filter("city", "Swansea")
    qtbot.waitUntil(lambda: showing("No matching rows"))
    clear = next(
        button
        for button in table.findChildren(QPushButton)
        if button.text() == "Clear search and filters"
    )
    qtbot.mouseClick(clear, Qt.MouseButton.LeftButton)
    assert table.get_row_ids("visible") == [1, 2]
    table.set_status("loading")
    assert showing("Loading records…")
    assert table.row_count(True) == 2
    table.set_status("error", message="Database unavailable")
    assert showing("Database unavailable")
    table.set_status()
    assert showing("2 of 2 rows")


@pytest.mark.qt_log_ignore("This plugin does not support grabbing the keyboard")
def test_keyboard_menu_and_clipboard_preserve_existing_copy(qtbot):
    table = DataTable(
        columns=["name", {"key": "value", "type": "currency"}, {"key": "extra", "visible": False}],
        data=[["Afon", 10, "private"], ["Meridian", 2, "notes"]],
        accessible_name="Job register",
        selection_mode="multiple",
    )
    qtbot.addWidget(table)
    table.show()
    view = table.findChild(QTableView)
    assert view.accessibleName() == "Job register"
    table.select_row(1)
    table.select_row(2)
    table.activateWindow()
    view.setFocus()
    qtbot.waitUntil(view.hasFocus)
    qtbot.keyClick(view, Qt.Key.Key_Down, Qt.KeyboardModifier.AltModifier)
    menu = table.findChild(QMenu)
    assert menu.isVisible()
    next(action for action in menu.actions() if action.text() == "Sort descending").trigger()
    menu.close()
    assert table.get_row_ids("visible") == [2, 1]
    table.copy_selected_rows()
    assert QApplication.clipboard().text().splitlines() == ["Meridian\t£2.00", "Afon\t£10.00"]
    table.copy_selected_rows(include_hidden=True, formatted=False)
    assert QApplication.clipboard().text().splitlines() == [
        "Meridian\t2\tnotes",
        "Afon\t10\tprivate",
    ]
    qtbot.keyClick(view, Qt.Key.Key_C, Qt.KeyboardModifier.ControlModifier)
    assert QApplication.clipboard().text() == "Meridian"


def test_layout_round_trips_with_added_and_removed_columns(qtbot):
    table = DataTable(columns=["a", "b", "c"], movable_columns=True)
    qtbot.addWidget(table)
    view = table.findChild(QTableView)
    view.horizontalHeader().moveSection(2, 0)
    table.set_column_width("c", 102)
    table.set_column_width("a", 140)
    table.hide_column("a")
    layout = loads(dumps(table.get_column_layout()))
    target = DataTable(columns=["a", "new", {"key": "c", "min_width": 120}])
    qtbot.addWidget(target)
    target.restore_column_layout(layout)
    state = target.get_column_layout()["columns"]
    assert [(item["key"], item["width"], item["visible"]) for item in state] == [
        ("c", 120, True),
        ("a", 140, False),
        ("new", 128, True),
    ]
    target.show_column("a")
    assert target.findChild(QTableView).columnWidth(0) == 140
    with pytest.raises(ValueError, match="Duplicate"):
        target.restore_column_layout({"version": 1, "columns": [state[0], state[0]]})
    assert target.get_column_layout()["columns"][0] == state[0]


def test_snapshot_lookup_and_gui_thread_guard(qtbot):
    table = DataTable(columns=["name"], data=[{"name": "Afon", "metadata": ["first"]}])
    qtbot.addWidget(table)
    (ident,) = table.get_row_ids()
    row = table.get_row(ident)
    row["metadata"].append("local change")
    assert table.get_row(ident)["metadata"] == ["first"]
    with pytest.raises(KeyError):
        table.get_row("unknown")
    with ThreadPoolExecutor() as worker:
        for callback, argument in (
            (table.add_row, ["other"]),
            (table.search, "Afon"),
            (table.get_column_values, "name"),
            (table.set_stretch_columns, True),
            (table.select_rows, [ident]),
            (table.update_selected_rows, {"name": "Changed"}),
        ):
            with pytest.raises(RuntimeError, match="GUI thread"):
                worker.submit(callback, argument).result()
    assert table.get_row_ids() == [ident]


def test_formatter_search_and_per_column_delegate(qtbot):
    table = DataTable(
        columns=[ColumnConfig("name", formatter=lambda value: f"Job {value}")], data=[[42]]
    )
    qtbot.addWidget(table)
    view = table.findChild(QTableView)
    assert view.model().index(0, 0).data() == "Job 42"
    table.search("Job")
    assert table.get_row_ids("visible") == [1]
    table.set_column_delegate("name", QStyledItemDelegate)
    assert type(view.itemDelegateForColumn(0)) is QStyledItemDelegate
    table.set_column_delegate("name", None)
    assert view.itemDelegateForColumn(0) is None


def test_optional_narrow_filter_bar_expands_vertically(qtbot):
    table = DataTable(columns=["name"], filterable=True, collapse_filters_at=500)
    qtbot.addWidget(table)
    table.resize(300, 330)
    table.show()
    buttons = {button.text(): button for button in table.findChildren(QPushButton)}
    assert buttons["Filters"].isVisible()
    assert not buttons["Apply"].isVisible()
    buttons["Filters"].click()
    assert buttons["Apply"].isVisible()
    table.resize(650, 330)
    assert not buttons["Filters"].isVisible() and buttons["Apply"].isVisible()
