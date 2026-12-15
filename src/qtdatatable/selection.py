"""Translate selected proxy ranges and notify only interested observers."""

from collections.abc import Iterator
from copy import deepcopy
from typing import TYPE_CHECKING

from PySide6.QtCore import QMetaMethod

if TYPE_CHECKING:
    from .table import DataTable


def selected_source_rows(table: "DataTable") -> Iterator[int]:
    table._model.check_thread()
    selection = table._view.selectionModel().selection()
    ranges = sorted(
        (span.top(), span.bottom()) for span in map(selection.at, range(selection.count()))
    )
    previous = -1
    merged = []
    for first, last in ranges:
        merged.append(range(max(first, previous + 1), last + 1))
        previous = max(previous, last)
    return table._proxy.record_rows(row for span in merged for row in span)


def selection_changed(table: "DataTable") -> None:
    rows = list(table._selected_source_rows())
    ids = [table._model.stored_id(row) for row in rows]
    membership = frozenset(ids)
    if table._selected_ids == membership:
        return
    table._selected_ids = membership
    if hasattr(table, "_status_timer"):
        table._schedule_status()
    id_observers = table.isSignalConnected(QMetaMethod.fromSignal(table.selection_ids_changed))
    row_observers = table.isSignalConnected(QMetaMethod.fromSignal(table.selection_changed))
    if row_observers:
        table.selection_changed.emit(
            [deepcopy(ident) for ident in ids], [table._model.snapshot(row) for row in rows]
        )
    if id_observers:
        table.selection_ids_changed.emit([deepcopy(ident) for ident in ids])
