import csv
import json
from datetime import date
from decimal import Decimal
from threading import get_ident

import pytest
from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication, QLineEdit, QListView, QMenu, QPushButton

from qtdatatable import (
    Column,
    DataTable,
    ImportValidationError,
    Page,
    PageController,
    PageRequest,
)
from qtdatatable.menus import populate_values


@pytest.fixture
def table(qtbot):
    widget = DataTable(
        columns=[
            Column("note").editable().max_length(20),
            Column("hidden").hide(),
            Column("code").editable(),
            Column("cost").currency().editable().minimum(1).required(),
        ],
        row_key="id",
        data=[
            {"id": "a", "note": "blue blue", "code": "A", "cost": Decimal("3.50")},
            {"id": "b", "note": "Blue", "code": "B", "cost": Decimal("2")},
            {"id": "c", "note": "Blue", "code": "C", "cost": Decimal("1")},
        ],
        selection_mode="cells",
        show_changes=True,
        movable_columns=True,
    )
    qtbot.addWidget(widget)
    widget.resize(800, 400)
    widget.show()
    widget.sort_by("cost")
    widget.set_range_filter("cost", minimum=Decimal(2))
    return widget


def test_selection_clearing_in_visual_order_and_undo(table, qtbot):
    table._view.horizontalHeader().moveSection(2, 0)
    table.select_cells("a", "note", "b", "code")
    assert table.get_selected_cells() == [
        ("b", "code"),
        ("b", "note"),
        ("a", "code"),
        ("a", "note"),
    ]
    assert table.get_selected_ids() == ["b", "a"]
    table.copy_selected_cells()
    assert QApplication.clipboard().text().splitlines() == ["B\tBlue", "A\tblue blue"]
    table.clear_selected_cells()
    assert table.get_column_values("note") == [None, None, "Blue"]
    assert table.pending_count() == 2
    assert table.undo() and not table.has_changes()
    table.select_cells("b", "code", "a", "cost")
    with pytest.raises(ValueError, match="Required"), qtbot.assertNotEmitted(table.data_changed):
        table.clear_selected_cells()
    with pytest.raises(ValueError):
        table.select_cells("a", "note", "c", "note")
    assert not table.has_changes()


def test_find_replace_respects_filters_and_validation(table):
    assert table.find_next("Blue", case_sensitive=True)
    assert table.get_selected_cells() == [("b", "note")]
    assert table.replace_text("blue", "navy") == 1
    assert table.get_cell("b", "note") == "navy"
    assert table.undo()
    with pytest.raises(ValueError):
        table.replace_text("blue", "too long for two", all_matches=True)
    assert not table.has_changes()
    assert table.replace_text("blue", "green", all_matches=True, column_key="note") == 3
    assert table.get_column_values("note") == ["green green", "green", "Blue"]
    assert table.undo() and not table.has_changes()
    assert table.redo() and table.pending_count() == 2
    with pytest.raises(ValueError):
        table.replace_text("", "a")
    assert not table.find_next("no match")
    table.show_find_replace()
    dialog = table._replace_dialog
    dialog.query.setText("green")
    dialog.replacement.setText("red")
    dialog.run("all")
    assert table.get_cell("b", "note") == "red"
    dialog.close()


def test_shortcuts_and_dirty_notifications(table, qtbot):
    changed = []
    table.changes_changed.connect(changed.append)
    table.set_shortcut("clear_cells", "Ctrl+K")
    table.set_shortcut("find", "Ctrl+J")
    table.set_shortcut("undo", None)
    assert table._controls.search.toolTip()
    assert table._actions["undo"].shortcut().isEmpty()
    table.activateWindow()
    table._view.setFocus()
    qtbot.waitUntil(table._view.hasFocus)
    table.select_cells("a", "code", "a", "code")
    qtbot.keyClick(table._view, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
    assert table.get_cell("a", "code") is None
    qtbot.waitUntil(table._pending_label.isVisible)
    table.update_row("a", {"code": "X"})
    table.add_row({"id": "d"})
    table.delete_rows(["d", "b"])
    assert table.pending_count() == 2
    table.sync_rows([{"id": "a", "note": "saved"}])
    assert changed == [1, 2, 1]
    table.revert_changes()
    assert changed[-1] == 0 and table.has_row("b")
    table.set_cell("b", "code", "new")
    table.accept_changes()
    assert changed[-2:] == [1, 0]


def test_preferences(table, qtbot, tmp_path):
    settings = QSettings(str(tmp_path / "app.ini"), QSettings.Format.IniFormat)
    assert not table.bind_settings(settings, "results")
    table.search("blue")
    table.hide_column("code")
    qtbot.waitUntil(lambda: settings.contains("results"))
    state = table.get_view_state()
    assert json.loads(settings.value("results")) == state
    table.show_column("code")
    table.close()
    settings.sync()
    other = DataTable(columns=["note", "hidden", "code", "cost"])
    qtbot.addWidget(other)
    assert other.bind_settings(settings, "results")
    assert other.get_view_state() == table.get_view_state()
    other.clear_search()
    other.save_settings()
    assert json.loads(settings.value("results"))["search"] == ""
    with pytest.raises(ValueError, match="already"):
        other.bind_settings(settings, "new")


def test_csv_atomic_import_row_validation_and_mapping(qtbot, tmp_path):
    t = DataTable(
        columns=[
            Column("id").integer(),
            Column("value").currency().minimum(1).required(),
            Column("days")
            .integer()
            .validate_row(lambda v, r: "Too late" if v > r["value"] else None),
            Column("fee").computed(lambda r: r["value"] * 2, dependencies=["value"]),
        ],
        row_key="id",
    )
    qtbot.addWidget(t)
    path = tmp_path / "import.csv"
    path.write_text("ref;net;days;extra\n1;4;2;x\n2;0;3;y\n3;5;7;z\n1;2;2;z\n")
    mapping = {"ref": "id", "net": "value", "days": "days"}
    with pytest.raises(ImportValidationError) as exc, qtbot.assertNotEmitted(t._model.rowsInserted):
        t.import_csv(path, mapping=mapping, delimiter=";")
    assert len(exc.value.errors) == 3
    assert "Row 3" in str(exc.value) and "Too late" in str(exc.value)
    assert t.row_count() == 0
    path.write_text("ref;net;days;extra\n1;4;2;x\n2;3.25;3;y\n", encoding="utf-8-sig")
    with qtbot.waitSignal(t._model.rowsInserted) as signal:
        assert t.import_csv(path, mapping=mapping, delimiter=";") == [1, 2]
    assert signal.args[1:] == [0, 1]
    assert t.get_cell(2, "fee") == Decimal("6.50") and t.pending_count() == 2
    with pytest.raises(ImportValidationError, match="Duplicate"):
        t.import_csv(path, mapping=mapping, delimiter=";")
    t.revert_changes()
    assert not t.row_count()


def test_csv_syntax_and_id_errors_identify_file_positions(table, qtbot, tmp_path):
    path = tmp_path / "import.csv"
    with qtbot.assertNotEmitted(table._model.rowsInserted):
        path.write_text('id,cost\nd,3\ne,"4')
        with pytest.raises(ImportValidationError, match="CSV line 3"):
            table.import_csv(path)
        path.write_text("id,cost\nd,3\n,4")
        with pytest.raises(ImportValidationError, match="Row 3") as exc:
            table.import_csv(path)
    assert "Missing row ID" in str(exc.value) and "Row 1" not in str(exc.value)
    assert not table.has_changes()


def test_excel_named_sheet_and_required_fields(qtbot, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    t = DataTable(
        columns=[Column("due").date().required(), Column("status").choices(["Done", "Due"])]
    )
    qtbot.addWidget(t)
    book = openpyxl.Workbook()
    sheet = book.create_sheet("Invoices")
    sheet.append(["due", "status"])
    sheet.append([date(2026, 3, 8), "Done"])
    path = tmp_path / "jobs.xlsx"
    book.save(path)
    assert t.import_excel(path, sheet="Invoices") == [1]
    assert t.get_cell(1, "due") == date(2026, 3, 8)
    sheet.append(["=1+1", "Due"])
    book.save(path)
    with pytest.raises(ImportValidationError, match="literal"):
        t.import_excel(path, sheet="Invoices")
    assert t.row_count() == 1


def test_dynamic_choices(qtbot):
    t = DataTable(columns=[Column("status").badge()], data=[["Open"]])
    qtbot.addWidget(t)

    def choices():
        box = t._controls.choice
        return [box.itemText(i) for i in range(box.count())]

    t.add_row(["Closed"])
    qtbot.waitUntil(lambda: choices() == ["Any", "Open", "Closed"])
    t.set_cell(1, "status", "Pending")
    qtbot.waitUntil(lambda: choices() == ["Any", "Pending", "Closed"])
    t.delete_row(2)
    qtbot.waitUntil(lambda: choices() == ["Any", "Pending"])


def test_searchable_menu_and_lazy_groups(qtbot):
    t = DataTable(columns=["id", "group"], data=[[i, "A"] for i in range(500)])
    qtbot.addWidget(t)
    menu = QMenu(t)
    populate_values(t, menu, "id")
    assert len(menu.actions()) < 10
    menu.findChild(QLineEdit).setText("488")
    model = menu.findChild(QListView).model()
    assert model.rowCount() == 1
    assert model.setData(
        model.index(0, 0), Qt.CheckState.Checked.value, Qt.ItemDataRole.CheckStateRole
    )
    menu.findChild(QPushButton).click()
    assert t.get_column_values("id", "visible") == [488]
    t.clear_filters()
    t.group_by("group")
    first = t._groups.topLevelItem(0)
    assert not first.childCount()
    first.setExpanded(True)
    assert first.childCount() == 201
    t._groups.activate(first.child(200))
    assert first.childCount() == 401


def test_bounded_search_and_stale_snapshot(qtbot):
    threads = []
    t = DataTable(
        columns=[Column("n").fmt(lambda v: threads.append(get_ident()) or f"label{v}")],
        data=[[i] for i in range(1500)],
    )
    qtbot.addWidget(t)
    with qtbot.waitSignal(t.search_finished) as done:
        t.search_async("label1499")
        assert len(threads) <= 256
    assert done.args == ["label1499", 1] and set(threads) == {get_ident()}
    t.clear_search()
    worker = t.search_async("label1")
    t.set_cell(1, "n", 2)
    qtbot.waitUntil(lambda: not worker.is_alive())
    assert t.row_count(True) == 1500


class Provider:
    bad = False

    def fetch_page(self, request, cancelled):
        if request.search == "broken":
            raise RuntimeError("offline")
        count = 5
        start = request.page * request.size
        records = [
            {"id": i, "note": request.search}
            for i in range(start, min(start + request.size, count))
        ]
        if self.bad and request.page == 1:
            records.pop()
        return Page(records, count, {})


def test_first_scoped_query_cannot_fall_back_to_an_unfiltered_export(table, qtbot, tmp_path):
    pages = PageController(table, Provider(), page_size=2)
    path = tmp_path / "records.csv"
    path.write_text("original")
    pages.load(PageRequest(search="cancelled"))
    with pytest.raises(ValueError, match="Load a page"):
        pages.export_csv(path, scope="matching")
    pages.cancel()
    with pytest.raises(ValueError, match="Load a page"):
        pages.export_csv(path, scope="matching")
    errors = []
    pages.load(PageRequest(search="broken"), on_error=errors.append)
    qtbot.waitUntil(lambda: bool(errors))
    with pytest.raises(ValueError, match="Load a page"):
        pages.export_csv(path, scope="matching")
    assert path.read_text() == "original"
    with qtbot.waitSignal(pages.page_changed):
        pages.load(PageRequest(search="paid"))
    with qtbot.waitSignal(pages.export_finished) as result:
        pages.export_csv(path, scope="matching")
    assert result.args == [None] and path.read_text().count("paid") == 5


def test_controller_commits_only_successful_queries(table, qtbot, tmp_path):
    provider = Provider()
    pages = PageController(table, provider, page_size=2)
    pages.show_pagination([2, 3])
    with qtbot.waitSignal(pages.page_changed):
        pages.load(PageRequest(size=2, search="paid"))
    pager = pages._pager
    assert not pager.previous.isEnabled() and pager.next.isEnabled()
    with qtbot.waitSignal(pages.page_changed):
        pager.next.click()
    assert pages.request.page == 1
    with qtbot.waitSignal(pages.page_changed):
        pager.resize_page(1)
    assert pages.request.page == 0 and pages.request.size == 3
    pages.load(PageRequest(search="cancelled"))
    pages.cancel()
    errors = []
    pages.load(PageRequest(search="broken"), on_error=errors.append)
    qtbot.waitUntil(lambda: bool(errors))
    assert pages.request.search == "paid" and table.get_row(0)["note"] == "paid"
    path = tmp_path / "records.csv"
    with qtbot.waitSignal(pages.export_finished) as signal:
        pages.export_csv(path, scope="matching")
    assert signal.args == [None]
    with path.open() as f:
        assert [row["note"] for row in csv.DictReader(f)] == ["paid"] * 5
    original = path.read_bytes()
    provider.bad = True
    with qtbot.waitSignal(pages.export_finished) as signal:
        pages.export_csv(path, scope="matching")
    assert isinstance(signal.args[0], ValueError)
    assert path.read_bytes() == original
    table.set_cell(0, "note", "changed")
    assert not pager.next.isEnabled()
    pages.hide_pagination()
    assert pager.isHidden()


def test_cell_sync_preserves_coordinates_after_reordering(table):
    table.select_cells("b", "note", "b", "note")
    table.sync_rows([{"id": "b", "note": "updated", "cost": Decimal("6")}])
    assert table.get_selected_cells() == [("b", "note")]
    table.clear_selected_cells()
    assert table.get_cell("b", "cost") == Decimal("6")


def test_count_change_does_not_overwrite_export(table, qtbot, tmp_path):
    class Changing(Provider):
        def fetch_page(self, request, cancelled):
            if request.page == 1:
                return Page([{"id": 3}], 4, {})
            return super().fetch_page(request, cancelled)

    pages = PageController(table, Changing(), page_size=3)
    path = tmp_path / "export.csv"
    path.write_text("original")
    with qtbot.waitSignal(pages.export_finished) as signal:
        pages.export_csv(path, scope="matching")
    assert "count changed" in str(signal.args[0])
    assert path.read_text() == "original"
