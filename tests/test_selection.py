import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QTableView

from qtdatatable import DataTable


def test_batch_selection_and_actions_use_stable_ids(qtbot):
    table = DataTable(
        columns=["name", "status"],
        row_key="id",
        data=[
            {"id": name.lower(), "name": name, "status": "Done" if name == "C" else "New"}
            for name in "DABC"
        ],
        selection_mode="multiple",
    )
    qtbot.addWidget(table)
    table.sort_by("name")
    table.set_filter("status", "New")
    changes = []
    table.selection_ids_changed.connect(changes.append)
    table.select_rows(iter(["d", "a", "c", "d"]))
    assert changes == [["a", "d"]]
    with pytest.raises(KeyError):
        table.select_rows(["b", "unknown"])
    assert table.get_selected_ids() == ["a", "d"]
    table.select_rows(["b"], replace=False)
    assert table.get_selected_ids() == ["a", "b", "d"]
    table.select_rows([])
    assert table.get_selected_ids() == []
    table.select_all()
    assert table.get_selected_ids() == ["a", "b", "d"]
    with pytest.raises(ValueError, match="immutable"):
        table.update_selected_rows({"id": "new"})
    table.select_rows(["b", "d"])
    table.update_selected_rows({"status": "Done"})
    assert table.get_selected_ids() == []
    assert table.get_row_ids("visible") == ["a"]
    assert table.find_row_ids("status", "Done") == ["d", "b", "c"]
    table.clear_filters()
    table.select_rows(["b", "d"])
    table.delete_selected_rows()
    assert table.get_row_ids("visible") == ["a", "c"]
    table.delete_selected_rows()
    assert table.row_count() == 2


def test_single_and_disabled_selection_and_scroll(qtbot):
    for enabled in (True, False):
        table = DataTable(columns=["x"], data=[[n] for n in range(100)], selectable=enabled)
        qtbot.addWidget(table)
        table.resize(400, 220)
        table.show()
        table.select_all()
        assert not table.get_selected_ids()
        table.select_rows([1])
        if enabled:
            with pytest.raises(ValueError, match="multiple"):
                table.select_rows([1, 2])
        assert table.scroll_to_row(100)
        assert table.findChild(QTableView).verticalScrollBar().value() > 0
        assert table.get_selected_ids() == ([1] if enabled else [])
        table.set_filter("x", 0)
        assert not table.scroll_to_row(100)
        with pytest.raises(KeyError):
            table.scroll_to_row(999)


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
