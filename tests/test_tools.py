import csv
import json
from datetime import date
from decimal import Decimal
from itertools import permutations

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QComboBox

from qtdatatable import (
    DEFAULT_RIBBON,
    CellStyle,
    Column,
    DataTable,
    Filter,
    FilterGroup,
    ThemeConfig,
)


@pytest.fixture
def table(qtbot):
    t = DataTable(
        columns=[
            Column("name").primary().editable().required().max_length(8),
            Column("n").integer().editable().minimum(1).maximum(50),
            Column("fee").currency().computed(lambda r: r["n"] * 2, dependencies=["n"]),
            Column("who").lookup({1: "Zoe", 2: "Alice"}).editable(),
        ],
        row_key="id",
        data=[
            {"id": "a", "n": 3, "name": "One", "who": 1},
            {"id": "b", "n": 1, "name": "Two", "who": 2},
        ],
    )
    qtbot.addWidget(t)
    t.resize(720, 350)
    t.show()
    return t


def test_all_ribbons_and_state(table):
    table.sort_by("n")
    table.search("One")
    table.set_filter("n", 3)
    table.select_row("a")
    table._filter_toggle.click()
    for n in range(4):
        for order in permutations(DEFAULT_RIBBON, n):
            table.set_ribbon(order)
            QApplication.processEvents()
            assert table.ribbon == order
            assert tuple(sorted(order, key=lambda k: table._controls.widgets[k].x())) == order
            assert table._filter_panel.isVisible() == ("filters" in order)
            assert table._find.isEnabled() == ("search" in order)
            assert table.get_selected_ids() == ["a"]
            assert table._search_input.text() == "One"
            if not order:
                assert table._view.y() == 0
    for bad in ("search", ["test"], ["columns", "columns"]):
        with pytest.raises((ValueError, TypeError)):
            table.set_ribbon(bad)
        assert table.ribbon == order
    table.remove_ribbon_item("filters")
    table.add_ribbon_item("filters")
    assert table._filter_panel.isVisible()
    table.clear_search_and_filters()
    assert table.get_row_ids("visible") == ["b", "a"]


def test_choices_computed_and_paste(table, qtbot, tmp_path):
    table.sort_by("who")
    assert table.get_row_ids("visible") == ["b", "a"]
    table.select_row("b")
    edits = []
    table.data_edited.connect(lambda *args: edits.append(args))
    with pytest.raises(ValueError), qtbot.assertNotEmitted(table.data_changed):
        table.paste("Try\t3\nBad\t-1")
    table.paste("Try\t3\nBest\t6")
    assert table.get_column_values("fee", "visible") == [6, 12] and len(edits) == 6
    assert table.undo() and not table.has_changes()
    assert table.redo() and table.has_changes()
    table.set_cell("a", "n", 9)
    assert len(edits) == 6
    assert table.get_cell("a", "fee") == 18
    with pytest.raises(ValueError):
        table.set_cell("a", "fee", 1)
    table.search("zoe")
    assert table.get_row_ids("visible") == ["a"]
    table.export_csv(tmp_path / "rows.csv", scope="visible")
    with open(tmp_path / "rows.csv", newline="") as f:
        assert list(csv.reader(f))[1] == ["Best", "9", "18", "1"]
    table.clear_search()
    index = table._proxy.index(0, 3)
    table._view.setCurrentIndex(index)
    qtbot.keyClick(table._view, Qt.Key.Key_Return)
    box = table._view.findChild(QComboBox)
    assert box.currentText() == "Alice"
    box.setCurrentIndex(1)
    qtbot.keyClick(box, Qt.Key.Key_Return)
    assert table.get_cell("b", "who") == 1


def test_changes_and_revert(table):
    old = table.get_data()
    table.update_row("b", {"name": "New"})
    table.delete_row("a")
    table.add_row({"id": "c", "n": 4})
    changes = table.get_changes()
    assert changes["fields"] == {"b": ("name",)}
    assert changes["original"]["b"]["name"] == "Two"
    assert table.get_inserted_rows()[0]["id"] == "c"
    assert table.get_deleted_rows() == [old[0]]
    table.set_row_error("b", "Conflict")
    assert table.get_updated_rows()[0]["name"] == "New"
    table.revert_changes()
    assert table.get_data() == old and not table.has_changes()
    table.delete_row("b")
    table.accept_changes()
    assert not table.has_changes()


def test_nested_filters_sort_totals_state(table):
    table.set_filters(
        [
            Filter("n", "range", Decimal("1"), 4),
            FilterGroup("or", [Filter("who", "in", [1]), Filter("name", "contains", "Two")]),
        ]
    )
    table.set_sort([("n", False), ("name", True)])
    table.select_row("a")
    assert table.aggregate("fee", "average") == 4
    assert table.aggregate("fee", scope="selected") == 6
    table.show_total("fee")
    state = json.loads(json.dumps(table.get_view_state()))
    table.clear_filters()
    table.clear_sort()
    table.restore_view_state(state)
    assert table.get_view_state() == state
    with pytest.raises(ValueError):
        table.set_filters([Filter("name", "exact", "One"), Filter("n", "range", 3, 1)])
    assert table.row_count(True) == 2
    table.set_cell("b", "n", 3)
    assert table.get_row_ids("visible") == ["a", "b"]
    table.set_filters(Filter("name", "null", True))
    assert table.row_count(True) == 0
    table.set_filters(Filter("name", "in", ["Two"]))
    assert table.get_row_ids("visible") == ["b"]
    table.auto_fit()


@pytest.mark.parametrize("theme", ["light", "dark", "system"])
def test_delegate_theme_keyboard_and_print(qtbot, theme, tmp_path):
    t = DataTable(
        columns=[
            Column("check").checkbox().editable(),
            Column("p").progress(),
            Column("open").action("Open"),
            Column("notes").multiline(),
            Column("time").duration(),
            Column("tags").tags(),
            Column("uri").link(),
            Column("icon").icon("•"),
            Column("img").thumbnail(),
        ],
        data=[[True, 0.5, None, "A\nB", 3900, "one,two", "here", None, None]],
        show_row_count=True,
        row_style=lambda row: CellStyle(bold=True),
    )
    qtbot.addWidget(t)
    t.resize(1150, 360)
    t.show()
    t.select_row(1)
    t.set_theme(ThemeConfig(mode=theme, density="compact", font_size=15))
    t.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
    assert not t.grab().isNull()
    assert t._proxy.index(0, 1).data(Qt.ItemDataRole.AccessibleTextRole) == "50%"
    assert t.get_cell(1, "time", formatted=True) == "01:05:00"
    qtbot.keyClick(t._view, Qt.Key.Key_Space)
    assert t.get_cell(1, "check") is False
    with qtbot.waitSignal(t.action_triggered) as event:
        t._on_click(t._proxy.index(0, 2))
    assert event.args == [1, "open"]
    t.export_pdf(tmp_path / "view.pdf")
    assert (tmp_path / "view.pdf").read_bytes().startswith(b"%PDF")
    t.resize(300, 360)
    assert t._controls.more.isVisible()


def test_row_validation_and_filters(qtbot):
    t = DataTable(
        columns=[
            Column("due").date(),
            Column("n")
            .integer()
            .editable()
            .validate_row(lambda v, r: "too big" if v > r["cap"] else None),
        ],
        data=[{"due": date.today(), "n": 2, "cap": 5}],
    )
    qtbot.addWidget(t)
    t.set_filters(Filter("due", "last_days", 2))
    assert t.row_count(True) == 1
    assert not t._proxy.setData(t._proxy.index(0, 1), "8")
    assert not t.has_changes()
    t._controls.column.setCurrentIndex(1)
    t._controls.mode.setCurrentIndex(1)
    t._filter_input.setText("bad")
    t._controls.submit()
    assert t._filter_input.text() == "bad" and t._filter_input.accessibleDescription()
    assert t.row_count(True) == 1


def test_group_freeze_actions_and_overlay(qtbot):
    t = DataTable(
        columns=[
            Column("name").width(200),
            Column("price").currency().width(200),
            Column("extra").width(200),
        ],
        data=[["A", 10, None], ["A", 15, None], ["B", 20, None]],
        loading_overlay=True,
    )
    qtbot.addWidget(t)
    t.resize(480, 500)
    t.show()
    t.group_by("name", subtotal="price")
    assert t._groups.topLevelItemCount() == 2
    first = t._groups.topLevelItem(0)
    assert first.text(2) == "£25.00"
    assert first.childCount() == 0
    first.setExpanded(True)
    t._groups.activate(first.child(0))
    assert t.get_selected_ids() == [1]
    t.freeze_columns(1)
    QApplication.processEvents()
    assert t._frozen.isVisible()
    assert t._frozen.selectionModel() == t._view.selectionModel()
    assert t._frozen.width() == 200
    t._view.horizontalScrollBar().setValue(120)
    assert t._frozen.horizontalScrollBar().value() == 0
    t.group_by(None)
    t.freeze_columns(0)
    calls = []
    t.add_toolbar_action("Process", calls.append)
    t._toolbar_layout.itemAt(0).widget().click()
    assert calls == [[1]]
    t.set_status("loading")
    assert t._overlay.isVisible()
    t.set_status()
    assert not t._overlay.isVisible()


def test_locale_rendering(qtbot):
    t = DataTable(
        columns=[
            Column("amount").currency(symbol="€"),
            Column("date").date(),
            Column("units").number(),
        ],
        data=[[Decimal("1234.50"), date(2026, 12, 14), 1000]],
        locale_name="de_DE",
    )
    qtbot.addWidget(t)
    assert "1.234,50" in t.get_cell(1, "amount", formatted=True)
    assert "14.12." in t.get_cell(1, "date", formatted=True)
    t.search("1.000,00")
    assert t.row_count(True) == 1


def test_distinct_filter_menu(table):
    from PySide6.QtWidgets import QMenu

    from qtdatatable.menus import populate_values

    menu = QMenu(table)
    populate_values(table, menu, "who")
    menu.actions()[-1].trigger()
    assert table.get_row_ids("visible") == ["b"]
    menu.actions()[-2].trigger()
    assert table.row_count(True) == 2


def test_persistent_order_and_partial_sync(table):
    table.update_row("a", {"name": "Changed"})
    table.sync_rows([{"id": "b", "name": "Fetched", "n": 4, "who": 2}])
    assert table.get_updated_rows() == [table.get_row("a")]
    table.revert_changes()
    assert table.get_cell("a", "name") == "One" and table.get_cell("b", "name") == "Fetched"


@pytest.mark.qt_log_ignore("This plugin does not support grabbing the keyboard")
def test_picker_find_and_filter_recovery(qtbot):
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QMenu

    t = DataTable(
        columns=["customer", "status"], column_menu=False, data=[["Afon", "Paid"], ["Bank", "Due"]]
    )
    qtbot.addWidget(t)
    t.resize(650, 350)
    t.show()
    t.activateWindow()
    t._view.setFocus()
    qtbot.waitUntil(t._view.hasFocus)
    qtbot.keySequence(t._view, QKeySequence(QKeySequence.StandardKey.Find))
    assert t._search_input.hasFocus()
    t.search("Afon")
    t.set_filter("status", "Due")
    qtbot.waitUntil(t._remove_one.isVisible)
    t._remove_one.click()
    assert t.get_row_ids("visible") == [1] and t._search_input.text() == "Afon"
    t.hide_column("status")
    t._columns_button.click()
    menu = t.findChild(QMenu)
    assert menu.isVisible()
    assert not menu.actions()[0].isEnabled()
    qtbot.keyClick(menu, Qt.Key.Key_Escape)
    assert not menu.isVisible()


@pytest.mark.parametrize("mode", ["light", "dark", "system"])
def test_long_rows_scroll_drag_and_theme_switch(qtbot, mode):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QPalette
    from PySide6.QtWidgets import QStyle, QStyleOptionSlider

    t = DataTable(
        columns=[Column("very long" * 20).width(190), Column("amount").progress().width(75)],
        data=[["long words " * 12, 0.25] for _ in range(100)],
        show_row_count=True,
    )
    qtbot.addWidget(t)
    t.resize(310, 270)
    t.show()
    t.set_theme(ThemeConfig(mode=mode, font_size=16))
    t.sort_by("very long" * 20)
    bar = t._view.verticalScrollBar()
    qtbot.waitUntil(bar.isVisible)
    opt = QStyleOptionSlider()
    bar.initStyleOption(opt)
    handle = bar.style().subControlRect(
        QStyle.ComplexControl.CC_ScrollBar, opt, QStyle.SubControl.SC_ScrollBarSlider, bar
    )
    start = handle.center()
    qtbot.mouseMove(bar, start)
    qtbot.mousePress(bar, Qt.MouseButton.LeftButton, pos=start)
    qtbot.mouseMove(bar, start + QPoint(0, 40))
    qtbot.mouseRelease(bar, Qt.MouseButton.LeftButton, pos=start + QPoint(0, 40))
    assert bar.value() > 0
    for state in ("ready", "loading", "error"):
        t.set_status(state)
        for enabled in (True, False):
            t.setEnabled(enabled)
            assert not t.grab().isNull()
            assert t._status_label.palette().color(
                QPalette.ColorRole.WindowText
            ) != t._status_bar.palette().color(QPalette.ColorRole.Window)


def test_cell_actions_and_conditionals(qtbot):
    t = DataTable(
        columns=[
            Column("name").style(lambda r: CellStyle(background="#112233")),
            Column("action").action("Open"),
        ],
        row_key="id",
        data=[{"id": 1, "name": "Z"}, {"id": 2, "name": "A"}],
        row_style=lambda r: CellStyle(background="#334455"),
    )
    qtbot.addWidget(t)
    t.resize(550, 220)
    t.show()
    t.sort_by("name")
    index = t._proxy.index(0, 1)
    with qtbot.waitSignal(t.cell_clicked) as single, qtbot.waitSignal(t.action_triggered) as action:
        t._view.setCurrentIndex(index)
        qtbot.keyClick(t._view, Qt.Key.Key_Return)
    assert single.args == action.args == [2, "action"]
    with qtbot.waitSignal(t.cell_double_clicked) as double:
        t._on_double_click(index)
    assert double.args == [2, "action"]
    t.clear_selection()
    t._view._set_hovered_row(-1)
    assert t._view.viewport().grab().toImage().pixelColor(45, 10).name() == "#112233"


def test_badge_contrast_selected(qtbot):
    from PySide6.QtGui import QColor

    from qtdatatable.formatters import _BADGES

    def luminance(color):
        values = QColor(color).getRgbF()[:3]
        return sum(
            (c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4) * weight
            for c, weight in zip(values, (0.2126, 0.7152, 0.0722), strict=True)
        )

    t = DataTable(
        columns=[Column("status").badge()],
        data=[[key] for key in _BADGES],
        selection_mode="multiple",
    )
    qtbot.addWidget(t)
    t.resize(450, 400)
    t.show()
    t.select_all()
    for mode in ("light", "dark"):
        t.set_theme(mode)
        pixels = t._view.viewport().grab().toImage()
        for i, badge in enumerate(_BADGES.values()):
            bg = badge.dark_background if mode == "dark" else badge.background
            fg = badge.dark_foreground if mode == "dark" else badge.foreground
            y = t._view.visualRect(t._proxy.index(i, 0)).center().y()
            scale = pixels.devicePixelRatio()
            assert pixels.pixelColor(int(12 * scale), int(y * scale)).name() == bg
            a, b = sorted((luminance(bg), luminance(fg)))
            assert (b + 0.05) / (a + 0.05) >= 4.5


def test_thumbnail_and_multiline_editor(qtbot, tmp_path):
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtWidgets import QPlainTextEdit

    file = tmp_path / "thumb.png"
    image = QImage(12, 12, QImage.Format.Format_RGB32)
    image.fill(QColor("#1298fe"))
    assert image.save(str(file))
    t = DataTable(
        columns=[Column("notes").multiline().editable(), Column("file").thumbnail()],
        data=[["A", str(file)]],
        row_height=64,
    )
    qtbot.addWidget(t)
    t.show()
    assert not t._view.viewport().grab().isNull()
    t.select_row(1)
    qtbot.keyClick(t._view, Qt.Key.Key_Return)
    area = t._view.findChild(QPlainTextEdit)
    area.setPlainText("A\nB")
    qtbot.keyClick(area, Qt.Key.Key_Tab)
    assert t.get_cell(1, "notes") == "A\nB"


@pytest.mark.qt_log_ignore("This plugin does not support grabbing the keyboard")
def test_row_menu_and_calendar(qtbot):
    from PySide6.QtCore import QDate
    from PySide6.QtWidgets import QCalendarWidget, QMenu

    t = DataTable(columns=[Column("due").date()], data=[[date(2026, 2, 1)], [date(2026, 1, 1)]])
    qtbot.addWidget(t)
    t.resize(660, 360)
    t.show()
    t.sort_by("due")
    actions = []
    t.add_row_action("Process", actions.append)
    t._row_menu(t._view.visualRect(t._proxy.index(0, 0)).center())
    menu = t.findChild(QMenu)
    menu.actions()[0].trigger()
    menu.close()
    assert actions == [[2]]
    t._filter_toggle.click()
    t._controls.calendar.click()
    picker = t.findChild(QCalendarWidget)
    picker.clicked.emit(QDate(2026, 1, 1))
    t._controls.mode.setCurrentIndex(1)
    t._controls.apply.click()
    assert t.get_row_ids("visible") == [2]
