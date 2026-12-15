"""Arrange source rows with a Python sort while preserving Qt indexes."""

from datetime import date, datetime
from decimal import Decimal
from typing import Any, TypeAlias

from PySide6.QtCore import QAbstractItemModel, QAbstractProxyModel, QModelIndex, QObject, Qt

from .model import DataTableModel, Index, RowId

_ROOT = QModelIndex()
_VERTICAL_SORT = QAbstractItemModel.LayoutChangeHint.VerticalSortHint
_LAYOUT_ARGS = ("QList<QPersistentModelIndex>", "QAbstractItemModel::LayoutChangeHint")


SortKey: TypeAlias = tuple[int, int | Decimal | str]


def sort_key(value: Any, empty: SortKey) -> SortKey:
    if value is None or value == "":
        return empty
    if isinstance(value, bool):
        return 2, int(value)
    if isinstance(value, int):
        return 0, value
    if isinstance(value, float):
        value = Decimal(str(value))
    if isinstance(value, Decimal):
        return empty if value.is_nan() else (0, value)
    if isinstance(value, date):
        day = value.toordinal() * 86_400_000_000
        if isinstance(value, datetime):
            offset = value.utcoffset()
            wall_time = ((value.hour * 60 + value.minute) * 60 + value.second) * 1_000_000
            if offset is not None:
                wall_time -= (offset.days * 86400 + offset.seconds) * 1_000_000
                wall_time -= offset.microseconds
            day += wall_time + value.microsecond
        return 1, day
    return 3, str(value).casefold()


class RowOrderModel(QAbstractProxyModel):
    """Expose a permutation of a flat source model to Qt's native row filter."""

    def __init__(self, source: DataTableModel, parent: QObject) -> None:
        super().__init__(parent)
        self._source = source
        self._order: list[int] | None = None
        self._positions: list[int] = []
        self.sorts: tuple[tuple[int, Qt.SortOrder], ...] = ()
        self._removing: list[RowId] | None = None
        self._batch_positions: dict[RowId, int] = {}
        source.removal_batch_started.connect(self._start_batch)
        source.removal_batch_finished.connect(self._finish_batch)
        self._column = -1
        self._direction = Qt.SortOrder.AscendingOrder
        self._keys: list[SortKey] = []
        self.setSourceModel(source)
        source.modelAboutToBeReset.connect(self.beginResetModel)
        source.modelReset.connect(self._reset)
        source.rowsAboutToBeInserted.connect(self._begin_insert)
        source.rowsInserted.connect(self._end_insert)
        source.rowsAboutToBeRemoved.connect(self._begin_remove)
        source.rowsRemoved.connect(self._end_remove)
        source.fields_committed.connect(self._fields_committed)
        source.dataChanged.connect(self._data_changed)

    def source_row(self, row: int) -> int:
        if self._removing is not None:
            return self._source.position(self._removing[row])
        return row if self._order is None else self._order[row]

    def ordered_row(self, source_row: int) -> int:
        if self._removing is not None:
            return self._batch_positions[self._source.stored_id(source_row)]
        return source_row if self._order is None else self._positions[source_row]

    def rowCount(self, parent: Index = _ROOT) -> int:
        return 0 if parent.isValid() else self._source.rowCount()

    def columnCount(self, parent: Index = _ROOT) -> int:
        return 0 if parent.isValid() else self._source.columnCount()

    def index(self, row: int, column: int, parent: Index = _ROOT) -> QModelIndex:
        if not parent.isValid() and 0 <= row < self.rowCount() and 0 <= column < self.columnCount():
            return self.createIndex(row, column)
        return QModelIndex()

    def parent(self, child: Index) -> QModelIndex:  # type: ignore[override]
        return QModelIndex()

    def mapToSource(self, proxyIndex: Index) -> QModelIndex:
        if not proxyIndex.isValid() or proxyIndex.model() is not self:
            return QModelIndex()
        return self._source.index(self.source_row(proxyIndex.row()), proxyIndex.column())

    def mapFromSource(self, sourceIndex: Index) -> QModelIndex:
        if not sourceIndex.isValid() or sourceIndex.model() is not self._source:
            return QModelIndex()
        return self.createIndex(self.ordered_row(sourceIndex.row()), sourceIndex.column())

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        return self._source.cell_data(self.source_row(index.row()), index.column(), role)

    def set_order(self, column: int, direction: Qt.SortOrder) -> None:
        self.set_orders(((column, direction),) if column >= 0 else ())

    def set_orders(self, sorts: tuple[tuple[int, Qt.SortOrder], ...]) -> None:
        if sorts != self.sorts:
            self.sorts = sorts
            self._column, self._direction = sorts[0] if sorts else (-1, Qt.SortOrder.AscendingOrder)
            self._relayout(self._rebuild())

    def _key(self, row: int, index: int, empty: SortKey) -> SortKey:
        column = self._source.columns[index]
        value = self._source.value_at(row, column.key)
        return sort_key(column.choices.get(value, value) if column.choices else value, empty)

    def _read_keys(self, rows: range) -> list[SortKey]:
        empty = (-1 if self._direction == Qt.SortOrder.DescendingOrder else 4, 0)
        return [self._key(row, self._column, empty) for row in rows]

    def _rebuild(self) -> list[int] | None:
        if self._column == -1:
            self._keys.clear()
            return None
        rows = range(self._source.rowCount())
        self._keys = self._read_keys(rows)
        return self._sorted_rows(rows)

    def _sorted_rows(self, rows: range | list[int]) -> list[int]:
        if len(self.sorts) > 1:
            result = list(range(self._source.rowCount()))
            for index, direction in reversed(self.sorts):
                descending = direction == Qt.SortOrder.DescendingOrder
                empty: SortKey = (-1 if descending else 4, 0)

                def key(row: int, i: int = index, e: SortKey = empty) -> SortKey:
                    return self._key(row, i, e)

                result.sort(key=key, reverse=descending)
            return result
        return sorted(
            rows,
            key=self._keys.__getitem__,
            reverse=self._direction == Qt.SortOrder.DescendingOrder,
        )

    def _set_mapping(self, order: list[int] | None) -> None:
        self._order = order
        self._positions = [] if order is None else [0] * len(order)
        if order is not None:
            for position, row in enumerate(order):
                self._positions[row] = position

    def _relayout(self, order: list[int] | None) -> None:
        if order == self._order:
            return
        self.layoutAboutToBeChanged[_LAYOUT_ARGS].emit([], _VERTICAL_SORT)  # type: ignore[index]
        persistent = self.persistentIndexList()
        source_rows = [self.source_row(index.row()) for index in persistent]
        self._set_mapping(order)
        self.changePersistentIndexList(
            persistent,
            [
                self.createIndex(row if order is None else self._positions[row], index.column())
                for row, index in zip(source_rows, persistent, strict=True)
            ],
        )
        self.layoutChanged[_LAYOUT_ARGS].emit([], _VERTICAL_SORT)  # type: ignore[index]

    def _reset(self) -> None:
        self._set_mapping(self._rebuild())
        self.endResetModel()

    def _begin_insert(self, parent: QModelIndex, first: int, last: int) -> None:
        self.beginInsertRows(_ROOT, first, last)

    def _end_insert(self, parent: QModelIndex, first: int, last: int) -> None:
        if self._order is not None:
            self._order.extend(range(first, last + 1))
            self._positions.extend(range(first, last + 1))
            self._keys.extend(self._read_keys(range(first, last + 1)))
        self.endInsertRows()
        if self._order is not None:
            self._relayout(self._sorted_rows(self._order))

    def _start_batch(self, positions: list[int]) -> None:
        if self._order is None:
            return
        # Group all removals at the tail once. Source ranges disappear in
        # descending order, so the surviving ordered positions stay fixed.
        removed = set(positions)
        self._relayout([r for r in self._order if r not in removed] + positions)
        self._removing = [self._source.stored_id(r) for r in self._order]
        self._batch_positions = {k: i for i, k in enumerate(self._removing)}

    def _finish_batch(self) -> None:
        if self._removing is not None:
            self._set_mapping([self._source.position(k) for k in self._removing])
            self._removing = None
            self._batch_positions.clear()

    def _begin_remove(self, parent: QModelIndex, first: int, last: int) -> None:
        order = self._order
        count = last - first + 1
        if self._removing is not None:
            self.beginRemoveRows(_ROOT, len(self._removing) - count, len(self._removing) - 1)
            return
        start = first
        if order is not None:
            positions = self._positions[first : last + 1]
            start = min(positions)
            if max(positions) - start + 1 != count:
                # Make the removed rows contiguous while preserving the relative order
                # and persistent indexes of all surviving rows.
                remaining = [row for row in order if not first <= row <= last]
                removed = [row for row in order if first <= row <= last]
                self._relayout(remaining + removed)
                start = len(remaining)
        self._removal_start = start
        self.beginRemoveRows(_ROOT, start, start + count - 1)

    def _end_remove(self, parent: QModelIndex, first: int, last: int) -> None:
        if self._order is not None:
            count = last - first + 1
            if self._removing is not None:
                del self._removing[-count:]
                del self._keys[first : last + 1]
                self.endRemoveRows()
                return
            del self._order[self._removal_start : self._removal_start + count]
            del self._keys[first : last + 1]
            self._set_mapping([row - count if row > last else row for row in self._order])
        self.endRemoveRows()

    def _fields_committed(self, spans: list[tuple[int, int, int]]) -> None:
        if self._order is None:
            return
        if len(self.sorts) > 1:
            self._relayout(self._rebuild())
            return
        changed = []
        for row, left, right in spans:
            if left <= self._column <= right:
                new_key = self._read_keys(range(row, row + 1))[0]
                if new_key != self._keys[row]:
                    self._keys[row] = new_key
                    changed.append(row)
        if len(changed) == 1:
            self._reposition(changed[0])
        elif changed:
            self._relayout(self._sorted_rows(range(len(self._order))))

    def _reposition(self, row: int) -> None:
        assert self._order is not None
        order = self._order
        previous = self._positions[row]
        low, high = 0, len(order) - 1
        key = self._keys[row]
        descending = self._direction == Qt.SortOrder.DescendingOrder
        while low < high:
            middle = (low + high) // 2
            other = order[middle + (middle >= previous)]
            other_key = self._keys[other]
            before = other < row if other_key == key else (other_key < key) != descending
            if before:
                low = middle + 1
            else:
                high = middle
        if low != previous:
            updated = order.copy()
            updated.pop(previous)
            updated.insert(low, row)
            self._relayout(updated)

    def _data_changed(self, first: QModelIndex, last: QModelIndex, roles: list[int]) -> None:
        if self._order is None or first.row() == last.row():
            self.dataChanged.emit(self.mapFromSource(first), self.mapFromSource(last), roles)
            return
        for row in range(first.row(), last.row() + 1):
            pos = self._positions[row]
            self.dataChanged.emit(
                self.createIndex(pos, first.column()), self.createIndex(pos, last.column()), roles
            )
