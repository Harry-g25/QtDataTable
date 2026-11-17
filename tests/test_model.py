import pytest
from PySide6.QtTest import QAbstractItemModelTester

from qtdatatable.columns import ColumnConfig
from qtdatatable.model import DataTableModel


def test_incremental_model(qtbot):
    model = DataTableModel((ColumnConfig("name"),), "id")
    tester = QAbstractItemModelTester(model, QAbstractItemModelTester.FailureReportingMode.Warning)
    assert tester.model() is model
    assert model.rowCount() == 0
    with qtbot.waitSignal(model.rowsInserted, timeout=500) as insert:
        assert model.append_rows([{"id": 3, "name": "A"}, {"id": 7, "name": "B"}]) == [3, 7]
    assert insert.args[1:] == [0, 1]
    with qtbot.waitSignal(model.dataChanged, timeout=500):
        model.update_row(7, {"name": "C"})
    with qtbot.waitSignal(model.rowsRemoved, timeout=500):
        model.delete_row(3)
    assert model.position(7) == 0
    assert model.snapshot(0) == {"id": 7, "name": "C"}
    with qtbot.waitSignal(model.modelReset, timeout=500):
        model.replace_rows([])
    assert model.rowCount() == 0


def test_invalid_batches_are_atomic(qtbot):
    model = DataTableModel((ColumnConfig("name"),), "id")
    model.append_rows([{"id": 1, "name": "A", "metadata": {"tags": ["safe"]}}])
    with pytest.raises(ValueError, match="Duplicate"):
        model.append_rows([{"id": 2}, {"id": 1}])
    with pytest.raises(ValueError, match="Missing"):
        model.replace_rows([{"id": 3}, {}])
    with pytest.raises(ValueError, match="immutable"):
        model.update_row(1, {"id": 4})
    with pytest.raises(TypeError, match="scalar"):
        model.update_row(1, {"name": ["invalid"]})
    with pytest.raises(KeyError, match="Unknown"):
        model.delete_row(2)
    snapshot = model.snapshot(0)
    snapshot["metadata"]["tags"].clear()
    assert model.snapshot(0)["metadata"]["tags"] == ["safe"]


def test_identifiers_require_value_equality(qtbot):
    model = DataTableModel((ColumnConfig("name"),), "id")
    with pytest.raises(ValueError, match="retain equality"):
        model.append_rows([{"id": object()}])
    assert model.append_rows([{"id": ("job", 12)}]) == [("job", 12)]


def test_bulk_edits_emit_precise_notices_after_full_validation(qtbot):
    model = DataTableModel((ColumnConfig("a"), ColumnConfig("b"), ColumnConfig("c")), None)
    model.append_rows([[0, 0, 0], [1, 1, 1], [2, 2, 2]])
    with qtbot.assertNotEmitted(model.dataChanged):
        with pytest.raises(TypeError, match="scalar"):
            model.update_rows({1: {"a": 10}, 2: {"b": []}})
    assert model.value_at(0, "a") == 0
    events = []
    cells = []
    model.value_changed.connect(lambda *args: events.append(args))
    model.dataChanged.connect(
        lambda first, last, roles: cells.append(
            (first.row(), last.row(), first.column(), last.column(), bool(roles))
        )
    )
    model.update_rows({2: {"a": 4, "meta": {"open": True}, "c": 5}, 1: {"a": 3}})
    assert events == [
        (2, "a", 1, 4),
        (2, "meta", None, {"open": True}),
        (2, "c", 1, 5),
        (1, "a", 0, 3),
    ]
    assert cells == [(0, 1, 0, 0, True), (1, 1, 2, 2, True)]
    with qtbot.assertNotEmitted(model.dataChanged):
        model.update_rows({2: {"hidden": 7}})
    assert events[-1] == (2, "hidden", None, 7)


def test_bulk_removals_coalesce_and_keep_lookup_current(qtbot):
    model = DataTableModel((ColumnConfig("value"),), None)
    model.append_rows([[number] for number in range(8)])
    with qtbot.assertNotEmitted(model.rowsRemoved):
        with pytest.raises(KeyError):
            model.delete_rows([1, 50])
    observed = []
    model.rowsRemoved.connect(
        lambda _, first, last: observed.append((first, last, model.position(8)))
    )
    model.delete_rows([2, 4, 5, 4])
    assert observed == [(3, 4, 5), (1, 1, 4)]
    assert [model.id_at(row) for row in range(model.rowCount())] == [1, 3, 6, 7, 8]
