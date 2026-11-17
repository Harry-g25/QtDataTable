import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableView

from qtdatatable import DataTable


def test_selection_by_id_through_changes(qtbot):
    table = DataTable(
        columns=["name"],
        row_key="id",
        data=[{"id": "A", "name": "Zoe"}, {"id": "B", "name": "Alice"}],
        selection_mode="multiple",
    )
    qtbot.addWidget(table)
    with qtbot.waitSignal(table.selection_changed) as selection:
        assert table.select_row("A")
    assert selection.args == [["A"], [{"id": "A", "name": "Zoe"}]]
    table.sort_by("name")
    assert table.get_selected_ids() == ["A"]
    assert table.select_row("B")
    assert table.get_selected_ids() == ["B", "A"]
    table.update_row("A", {"name": "Aaron"})
    table.add_row({"id": "C", "name": "Ann"})
    assert [row["name"] for row in table.get_selected_rows()] == ["Aaron", "Alice"]
    table.delete_row("B")
    assert table.get_selected_ids() == ["A"]
    table.clear_selection()
    assert not table.get_selected_rows()
    table.select_row("C")
    with qtbot.waitSignal(table.selection_changed) as reset:
        table.clear()
    assert reset.args == [[], []]
    with pytest.raises(KeyError):
        table.select_row("C")


def test_click_and_double_click_use_proxy_mapping(qtbot):
    table = DataTable(columns=["name"], data=[["Zoe"], ["Alice"]])
    qtbot.addWidget(table)
    table.show()
    table.sort_by("name")
    view = table.findChild(QTableView)
    point = view.visualRect(view.model().index(0, 0)).center()
    with qtbot.waitSignal(table.row_clicked) as clicked:
        qtbot.mouseClick(view.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert clicked.args == [2, {"name": "Alice"}]
    with qtbot.waitSignal(table.row_double_clicked) as double:
        qtbot.mouseDClick(view.viewport(), Qt.MouseButton.LeftButton, pos=point)
    assert double.args == clicked.args
    assert table.get_selected_ids() == [2]
    assert table.select_row(1)
    assert table.get_selected_ids() == [1]


def test_selection_can_be_disabled(qtbot):
    table = DataTable(columns=["name"], data=[["Zoe"]], selectable=False)
    qtbot.addWidget(table)
    assert not table.select_row(1)
    assert table.get_selected_ids() == []


def test_select_all_uses_row_ranges_and_copies_only_observed_payloads(qtbot, monkeypatch):
    table = DataTable(
        columns=["name", {"key": "private", "visible": False}],
        data=[["C", "x"], ["B", "y"], ["A", "z"]],
        selection_mode="multiple",
    )
    qtbot.addWidget(table)
    table.sort_by("name")
    view = table.findChild(QTableView)

    def unexpected_snapshot(*args):
        pytest.fail("Unobserved row snapshots were created")

    monkeypatch.setattr(table._model, "snapshot", unexpected_snapshot)
    with qtbot.waitSignal(table.selection_ids_changed) as event:
        view.selectAll()
    assert event.args == [[3, 2, 1]]
    assert table.get_selected_ids() == [3, 2, 1]
    with qtbot.assertNotEmitted(table.selection_ids_changed):
        table.clear_sort()
    assert table.get_selected_ids() == [1, 2, 3]
    table.search("B")
    assert table.get_selected_ids() == [2]


def test_sort_key_edit_notifies_when_selected_row_stops_matching(qtbot):
    table = DataTable(columns=["value"], data=[["C"], ["B"], ["A"]])
    qtbot.addWidget(table)
    table.sort_by("value")
    table.set_filter("value", "B")
    assert table.select_row(2)
    with qtbot.waitSignal(table.selection_ids_changed) as event:
        table.update_row(2, {"value": "D"})
    assert event.args == [[]]
    assert table.get_selected_ids() == []
    table.clear_filters()
    assert table.get_row_ids("visible") == [3, 1, 2]
