from datetime import date
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QComboBox, QLabel, QLineEdit, QTableView

from qtdatatable import DataTable


@pytest.mark.parametrize("edit_key", [Qt.Key.Key_F2, Qt.Key.Key_Return])
def test_editing_through_view_after_sorting(qtbot, edit_key):
    table = DataTable(
        columns=[
            {"key": "id", "editable": True},
            {"key": "price", "type": "currency"},
            {"key": "locked", "editable": False},
        ],
        data=[
            {"id": "A", "price": Decimal("10")},
            {"id": "B", "price": Decimal("2")},
        ],
        row_key="id",
        editable=True,
        searchable=False,
    )
    qtbot.addWidget(table)
    table.resize(500, 200)
    table.show()
    table.sort_by("price")
    view = table.findChild(QTableView)
    proxy = view.model()
    disabled = Qt.ItemFlag.ItemIsEditable
    assert not proxy.flags(proxy.index(0, 0)) & disabled
    assert not proxy.flags(proxy.index(0, 2)) & disabled
    view.setCurrentIndex(proxy.index(0, 1))
    qtbot.keyClick(view, edit_key)
    editor = view.findChild(QLineEdit)
    assert editor.text() == "2"
    editor.setText("12.50")
    with qtbot.waitSignal(table.data_changed) as event:
        qtbot.keyClick(editor, Qt.Key.Key_Return)
    assert event.args == ["B", "price", Decimal("2"), Decimal("12.50")]
    assert [row["id"] for row in table.get_data("visible")] == ["A", "B"]

    view.setCurrentIndex(proxy.index(1, 1))
    qtbot.keyClick(view, edit_key)
    editor = next(line for line in view.findChildren(QLineEdit) if line.isVisible())
    editor.setText("bad")
    with qtbot.waitSignal(table.edit_rejected) as rejected:
        qtbot.keyClick(editor, Qt.Key.Key_Return)
    assert rejected.args[:2] == ["B", "price"]
    assert table.get_data()[1]["price"] == Decimal("12.50")
    assert editor.isVisible() and editor.text() == "bad"
    assert editor.accessibleDescription()
    assert any(
        label.text() == editor.accessibleDescription() for label in table.findChildren(QLabel)
    )
    editor.setText("1")
    qtbot.keyClick(editor, Qt.Key.Key_Return)
    assert table.get_row_ids("visible") == ["B", "A"]
    assert not editor.isVisible()


def test_optional_domain_validator_only_applies_to_cell_edits(qtbot):
    table = DataTable(
        columns=[
            {
                "key": "amount",
                "type": "integer",
                "editable": True,
                "validator": lambda value: "Enter a positive amount" if value <= 0 else None,
            }
        ],
        data=[[10]],
    )
    qtbot.addWidget(table)
    table.show()
    view = table.findChild(QTableView)
    view.setCurrentIndex(view.model().index(0, 0))
    qtbot.keyClick(view, Qt.Key.Key_F2)
    editor = view.findChild(QLineEdit)
    editor.setText("-10")
    with qtbot.waitSignal(table.edit_rejected):
        qtbot.keyClick(editor, Qt.Key.Key_Tab)
    assert editor.text() == "-10"
    assert editor.accessibleDescription() == "Enter a positive amount"
    qtbot.keyClick(editor, Qt.Key.Key_Escape)
    assert table.get_row(1) == {"amount": 10}
    table.update_row(1, {"amount": -10})
    assert table.get_row(1) == {"amount": -10}


def test_boolean_editor_and_filtered_edit(qtbot):
    table = DataTable(
        columns=[{"key": "approved", "type": "boolean", "editable": True}, "name"],
        data=[[False, "Alice"]],
    )
    qtbot.addWidget(table)
    table.show()
    table.set_filter("approved", False)
    table.select_row(1)
    view = table.findChild(QTableView)
    qtbot.keyClick(view, Qt.Key.Key_F2)
    editor = view.findChild(QComboBox)
    assert editor.currentText() == "No"
    editor.setCurrentIndex(1)
    with qtbot.waitSignal(table.data_changed):
        qtbot.keyClick(editor, Qt.Key.Key_Return)
    assert table.get_data()[0]["approved"] is True
    assert table.row_count(visible=True) == 0
    assert table.get_selected_ids() == []


@pytest.mark.parametrize(
    ("kind", "valid", "expected", "invalid"),
    [
        ("integer", "-3", -3, "0.5"),
        ("number", "1.25", Decimal("1.25"), "NaN"),
        ("number", "1.25", Decimal("1.25"), "1e10000000"),
        ("percentage", ".25", Decimal("0.25"), "25%"),
        ("date", "2026-11-17", date(2026, 11, 17), "2026-02-29"),
    ],
)
def test_typed_validation(qtbot, kind, valid, expected, invalid):
    table = DataTable(columns=[{"key": "value", "type": kind}], data=[[None]], editable=True)
    qtbot.addWidget(table)
    proxy = table.findChild(QTableView).model()
    index = proxy.index(0, 0)
    assert proxy.setData(index, valid)
    assert table.get_data() == [{"value": expected}]
    assert not proxy.setData(index, invalid)
    assert table.get_data() == [{"value": expected}]


def test_programmatic_update_notifies_when_read_only(qtbot):
    table = DataTable(columns=["name"], data=[["A"]])
    qtbot.addWidget(table)
    proxy = table.findChild(QTableView).model()
    with qtbot.assertNotEmitted(table.data_changed):
        assert not proxy.setData(proxy.index(0, 0), "B")
        table.update_row(1, {"name": "A"})
    with qtbot.waitSignal(table.data_changed) as event:
        table.update_row(1, {"name": "B"})
    assert event.args == [1, "name", "A", "B"]
