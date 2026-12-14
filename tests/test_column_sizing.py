import pytest
from PySide6.QtWidgets import QHeaderView, QMenu, QTableView

from qtdatatable import Column, DataTable


def test_stretch_columns_fills_viewport_with_fixed_widths_minimums_and_scrollbars(qtbot):
    table = DataTable(
        columns=[
            Column("id").width(92),
            Column("name").min_width(140),
            "city",
            Column("notes").hide(),
        ],
        stretch_columns=True,
        show_row_numbers=True,
        data=[[i, "Name", "City", "Note"] for i in range(100)],
    )
    qtbot.addWidget(table)
    view = table.findChild(QTableView)
    table.resize(703, 270)
    table.show()

    def fills_viewport():
        return view.horizontalHeader().length() == view.viewport().width()

    qtbot.waitUntil(fills_viewport)
    assert table.get_column_width("id") == 92
    assert 0 <= (view.columnWidth(1) - 140) - (view.columnWidth(2) - 48) <= 1
    assert table.get_column_keys(visible=True) == ["id", "name", "city"]
    table.show_column("notes")
    assert fills_viewport()
    assert abs(view.columnWidth(2) - view.columnWidth(3)) <= 1
    table.hide_column("id")
    assert fills_viewport()
    assert table.get_column_width("id") == 92
    table.resize(200, 270)
    qtbot.waitUntil(lambda: view.horizontalScrollBar().isVisible())
    assert [view.columnWidth(i) for i in range(4)] == [0, 140, 48, 48]
    table.resize(810, 270)
    table.clear()
    qtbot.waitUntil(lambda: fills_viewport() and not view.verticalScrollBar().isVisible())


def test_stretch_changes_survive_layout_restore_and_can_be_reset(qtbot):
    table = DataTable(
        columns=["a", Column("b").stretch(), Column("c").width(130).hide()],
        movable_columns=True,
    )
    qtbot.addWidget(table)
    view = table.findChild(QTableView)
    header = view.horizontalHeader()
    table.resize(690, 260)
    table.show()
    original = table.get_column_layout()
    assert header.sectionResizeMode(0) == QHeaderView.ResizeMode.Interactive
    header.moveSection(2, 0)
    table.set_stretch_columns()
    table.show_column("c")
    assert table.get_column_keys() == ["c", "a", "b"]
    assert table.get_column_width("c") == 130
    assert abs(view.columnWidth(0) - view.columnWidth(1)) <= 1
    table.set_column_width("a", 105)
    table.set_column_stretch("c")
    saved = table.get_column_layout()
    assert [item["sizing"] for item in saved["columns"]] == ["stretch", "fixed", "stretch"]
    table.set_stretch_columns(False)
    assert [item["sizing"] for item in table.get_column_layout()["columns"]] == [
        "interactive",
        "fixed",
        "interactive",
    ]
    table.resize(800, 260)
    table.restore_column_layout(saved)
    assert header.length() == view.viewport().width()
    assert table.get_column_width("a") == 105
    table.set_column_stretch("b", False)
    assert header.sectionResizeMode(1) == QHeaderView.ResizeMode.Interactive
    table.reset_column_layout()
    assert table.get_column_keys() == ["a", "b", "c"]
    assert not table.is_column_visible("c")
    table.resize(690, 260)
    assert table.get_column_layout() == original


@pytest.mark.qt_log_ignore("This plugin does not support grabbing the keyboard")
def test_header_actions_stretch_and_reset(qtbot):
    table = DataTable(columns=["a", "b"], data=[[1, 2]])
    qtbot.addWidget(table)
    table.resize(570, 260)
    table.show()
    table.select_row(1)
    view = table.findChild(QTableView)
    table._open_keyboard_menu()
    menu = table.findChild(QMenu)
    actions = {action.text(): action for action in menu.actions()}
    actions["Stretch column"].trigger()
    assert view.columnWidth(0) == view.viewport().width() - 128
    actions["Reset column layout"].trigger()
    assert table.get_column_width("a") == 128
    menu.close()


def test_sizing_rejects_invalid_options_without_changing_layout(qtbot):
    with pytest.raises(TypeError, match="stretch_columns"):
        DataTable(columns=["a"], stretch_columns="all")
    with pytest.raises(ValueError, match="fixed width or stretch"):
        DataTable(columns=[Column("a").stretch().width(100)])
    with pytest.raises(ValueError, match="min_width"):
        DataTable(columns=[Column("a").min_width(0)])
    table = DataTable(columns=["a"])
    qtbot.addWidget(table)
    original = table.get_column_layout()
    with pytest.raises(TypeError):
        table.set_stretch_columns(1)
    with pytest.raises(TypeError):
        table.set_column_stretch("a", None)
    with pytest.raises(KeyError):
        table.set_column_stretch("unknown")
    assert table.get_column_layout() == original
