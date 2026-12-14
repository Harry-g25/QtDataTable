"""The source model owns records, identity and insertion order."""

from bisect import bisect_right
from collections.abc import Hashable, Iterable, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any, TypeAlias

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QObject,
    QPersistentModelIndex,
    Qt,
    QThread,
    Signal,
)

from .columns import NUMERIC_TYPES, ColumnConfig
from .editing import parse_input
from .formatters import format_value, validate_format

RowData: TypeAlias = dict[str, Any]
RowInput: TypeAlias = Mapping[str, Any] | Sequence[Any]
RowId: TypeAlias = Hashable
Index: TypeAlias = QModelIndex | QPersistentModelIndex
_SCALARS = (str, int, float, Decimal, date, type(None))
_ROOT = QModelIndex()
_CELL_ROLES = [
    int(Qt.ItemDataRole.DisplayRole),
    int(Qt.ItemDataRole.EditRole),
    int(Qt.ItemDataRole.ToolTipRole),
]


@dataclass(slots=True)
class _Record:
    id: RowId
    data: RowData


class DataTableModel(QAbstractTableModel):
    value_changed = Signal(object, str, object, object)
    edit_rejected = Signal(object, str, str)
    fields_committed = Signal(object)

    def __init__(
        self,
        columns: tuple[ColumnConfig, ...],
        row_key: str | None,
        parent: QObject | None = None,
        *,
        editable: bool = False,
    ) -> None:
        super().__init__(parent)
        if row_key is not None and (not isinstance(row_key, str) or not row_key.strip()):
            raise ValueError("row_key must be a non-blank string or None")
        for column in columns:
            validate_format(column)
        self.columns = columns
        self.row_key = row_key
        self._keys = tuple(column.key for column in columns)
        self._column_indexes = {key: index for index, key in enumerate(self._keys)}
        self._alignments = tuple(_column_alignment(column) for column in columns)
        self.editable_columns = tuple(
            column.key != row_key and (editable if column.editable is None else column.editable)
            for column in columns
        )
        self._positions: dict[RowId, int] = {}
        self._rows: list[_Record] = []
        self._next_id = 1
        self.last_edit_error: str | None = None
        self._deletion_offsets: tuple[list[int], list[int], int] | None = None

    def check_thread(self) -> None:
        if QThread.currentThread() != self.thread():
            raise RuntimeError("DataTable must be accessed on its GUI thread")

    def rowCount(self, parent: Index = _ROOT) -> int:
        return 0 if parent.isValid() else len(self._rows)

    def columnCount(self, parent: Index = _ROOT) -> int:
        return 0 if parent.isValid() else len(self.columns)

    def index(self, row: int, column: int, parent: Index = _ROOT) -> QModelIndex:
        if 0 <= row < len(self._rows) and 0 <= column < len(self.columns) and not parent.isValid():
            return self.createIndex(row, column)
        return QModelIndex()

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if role == Qt.ItemDataRole.DisplayRole:
            if orientation == Qt.Orientation.Horizontal and 0 <= section < len(self.columns):
                return self.columns[section].title
            if orientation == Qt.Orientation.Vertical and 0 <= section < len(self._rows):
                return section + 1
        if (
            role == Qt.ItemDataRole.TextAlignmentRole
            and orientation == Qt.Orientation.Horizontal
            and 0 <= section < len(self.columns)
        ):
            return _column_alignment(self.columns[section])
        return None

    def data(self, index: Index, role: int = Qt.ItemDataRole.DisplayRole) -> Any:
        if not index.isValid():
            return None
        return self.cell_data(index.row(), index.column(), role)

    def cell_data(self, row: int, col: int, role: int) -> Any:
        if role in (Qt.ItemDataRole.DisplayRole, Qt.ItemDataRole.ToolTipRole):
            column = self.columns[col]
            value = self._rows[row].data.get(column.key)
            return format_value(value, column)
        if role == Qt.ItemDataRole.EditRole:
            value = self._rows[row].data.get(self._keys[col])
            return value if isinstance(value, (bool, str)) or value is None else str(value)
        if role == Qt.ItemDataRole.TextAlignmentRole:
            return self._alignments[col]
        return None

    def alignment_at(self, column: int) -> Qt.AlignmentFlag:
        return Qt.AlignmentFlag(self._alignments[column])

    def flags(self, index: Index) -> Qt.ItemFlag:
        flags = super().flags(index)
        if index.isValid() and self.editable_columns[index.column()]:
            flags |= Qt.ItemFlag.ItemIsEditable
        return flags

    def setData(self, index: Index, value: Any, role: int = Qt.ItemDataRole.EditRole) -> bool:
        self.check_thread()
        self.last_edit_error = None
        if role != Qt.ItemDataRole.EditRole or not index.isValid():
            return False
        if not self.editable_columns[index.column()]:
            return False
        column = self.columns[index.column()]
        record = self._rows[index.row()]
        original = self.data(index, Qt.ItemDataRole.EditRole)
        if value == original or (original is None and value == ""):
            return True
        try:
            parsed = parse_input(value, column)
            # Validate that the configured display format can represent the input.
            format_value(parsed, column)
            if column.validator is not None:
                message = column.validator(parsed)
                if message is not None:
                    raise ValueError(message)
        except (ValueError, OverflowError) as error:
            self.last_edit_error = str(error) or "Enter a valid value"
            self.edit_rejected.emit(deepcopy(record.id), column.key, self.last_edit_error)
            return False
        self.update_row(record.id, {column.key: parsed})
        return True

    def value_at(self, row: int, key: str) -> Any:
        return self._rows[row].data.get(key)

    def fields_at(self, row: int) -> Mapping[str, Any]:
        return self._rows[row].data

    def id_at(self, row: int) -> RowId:
        return deepcopy(self._rows[row].id)

    def stored_id(self, row: int) -> RowId:
        return self._rows[row].id

    def has_row(self, row_id: RowId) -> bool:
        return row_id in self._positions

    def position(self, row_id: RowId) -> int:
        try:
            position = self._positions[row_id]
        except KeyError:
            raise KeyError(f"Unknown row ID: {row_id!r}") from None
        if self._deletion_offsets is not None:
            starts, counts, first = self._deletion_offsets
            blocks = bisect_right(starts, position, lo=first)
            position -= counts[blocks] - counts[first]
        return position

    def snapshot(self, row: int) -> RowData:
        return deepcopy(self._rows[row].data)

    def replace_rows(self, rows: Iterable[RowInput]) -> None:
        self.check_thread()
        records = self._prepare(rows, replacing=True)
        self.beginResetModel()
        self._rows = records
        self._positions = {record.id: index for index, record in enumerate(records)}
        self.endResetModel()

    def append_rows(self, rows: Iterable[RowInput]) -> list[RowId]:
        self.check_thread()
        records = self._prepare(rows, replacing=False)
        if not records:
            return []
        start = len(self._rows)
        self.beginInsertRows(QModelIndex(), start, start + len(records) - 1)
        self._rows.extend(records)
        self._positions.update((record.id, index) for index, record in enumerate(records, start))
        self.endInsertRows()
        return [deepcopy(record.id) for record in records]

    def update_row(self, row_id: RowId, changes: Mapping[str, Any]) -> None:
        self.check_thread()
        self.update_rows({row_id: changes})

    def _prepare_update(self, position: int, changes: Mapping[str, Any]) -> RowData:
        if not isinstance(changes, Mapping):
            raise TypeError("changes must be a mapping of field names to values")
        if self.row_key is not None and self.row_key in changes:
            raise ValueError(f"The row key {self.row_key!r} is immutable")
        values = self._copy_fields(changes)
        record = self._rows[position]
        return {
            key: new
            for key, new in values.items()
            if key not in record.data or not _same_value(record.data[key], new)
        }

    def update_rows(self, changes: Mapping[RowId, Mapping[str, Any]]) -> None:
        self.check_thread()
        if not isinstance(changes, Mapping):
            raise TypeError("changes must be a mapping of row IDs to field mappings")
        prepared = []
        for row_id, fields in changes.items():
            position = self.position(row_id)
            try:
                updates = self._prepare_update(position, fields)
            except (TypeError, ValueError) as error:
                raise type(error)(f"Row ID {row_id!r}: {error}") from error
            prepared.append((position, updates))
        events: list[tuple[RowId, str, Any, Any]] = []
        spans: list[tuple[int, int, int]] = []
        for position, updates in prepared:
            record = self._rows[position]
            columns = sorted(
                self._column_indexes[key] for key in updates if key in self._column_indexes
            )
            spans.extend((position, left, right) for left, right in contiguous_ranges(columns))
            events.extend(
                (deepcopy(record.id), key, deepcopy(record.data.get(key)), deepcopy(new))
                for key, new in updates.items()
            )
        for position, updates in prepared:
            self._rows[position].data.update(updates)
        if spans:
            self.fields_committed.emit(spans)
            rows_by_span: dict[tuple[int, int], list[int]] = {}
            for position, left, right in spans:
                rows_by_span.setdefault((left, right), []).append(position)
            for (left, right), positions in rows_by_span.items():
                for first, last in contiguous_ranges(sorted(positions)):
                    self.dataChanged.emit(
                        self.index(first, left), self.index(last, right), _CELL_ROLES
                    )
        for event in events:
            self.value_changed.emit(*event)

    def delete_row(self, row_id: RowId) -> None:
        self.delete_rows([row_id])

    def delete_rows(self, row_ids: Iterable[RowId]) -> None:
        self.check_thread()
        positions = sorted({self.position(row_id) for row_id in row_ids})
        if not positions:
            return
        runs = list(contiguous_ranges(positions))
        starts = [first for first, _ in runs]
        counts = [0]
        for first, last in runs:
            counts.append(counts[-1] + last - first + 1)
        try:
            for block in reversed(range(len(runs))):
                first, last = runs[block]
                self.beginRemoveRows(_ROOT, first, last)
                for record in self._rows[first : last + 1]:
                    del self._positions[record.id]
                del self._rows[first : last + 1]
                # During notifications, lookups see the current source positions.
                self._deletion_offsets = starts, counts, block
                self.endRemoveRows()
        finally:
            self._positions.update(
                (self._rows[row].id, row) for row in range(positions[0], len(self._rows))
            )
            self._deletion_offsets = None

    def _prepare(self, rows: Iterable[RowInput], *, replacing: bool) -> list[_Record]:
        if isinstance(rows, (str, bytes, Mapping)):
            raise TypeError("data must be an iterable of rows")
        records = []
        seen: set[RowId] = set()
        next_id = self._next_id
        for index, row in enumerate(rows):
            try:
                values = self._copy_row(row)
            except (TypeError, ValueError) as error:
                raise type(error)(f"Row {index + 1}: {error}") from error
            row_id: RowId
            if self.row_key is None:
                row_id = next_id
                next_id += 1
            else:
                candidate = values.get(self.row_key)
                if candidate is None or (isinstance(candidate, str) and not candidate.strip()):
                    raise ValueError(f"Row {index + 1}: Missing row ID in field {self.row_key!r}")
                try:
                    hash(candidate)
                except TypeError:
                    raise TypeError(
                        f"Row {index + 1}: ID in {self.row_key!r} must be hashable"
                    ) from None
                row_id = candidate
                if row_id != row_id:
                    raise ValueError(f"Row {index + 1}: Invalid ID in field {self.row_key!r}")
                assert isinstance(row, Mapping)
                original_id = row[self.row_key]
                if row_id != original_id or hash(row_id) != hash(original_id):
                    raise ValueError(
                        f"Row {index + 1}: ID in {self.row_key!r} must retain equality when copied"
                    )
                if row_id in seen or (not replacing and row_id in self._positions):
                    raise ValueError(f"Row {index + 1}: Duplicate row ID: {row_id!r}")
                seen.add(row_id)
            records.append(_Record(row_id, values))
        self._next_id = next_id
        return records

    def _copy_row(self, row: RowInput) -> RowData:
        if isinstance(row, Mapping):
            return self._copy_fields(row)
        if isinstance(row, Sequence) and not isinstance(row, (str, bytes)):
            if self.row_key is not None:
                raise TypeError("row_key requires mapping rows")
            if len(row) != len(self.columns):
                raise ValueError(f"Expected {len(self.columns)} cells, got {len(row)}")
            return self._copy_fields(dict(zip(self._keys, row, strict=True)))
        raise TypeError("Each row must be a mapping or a non-string sequence")

    def _copy_fields(self, values: Mapping[str, Any]) -> RowData:
        for key, value in values.items():
            if not isinstance(key, str):
                raise TypeError("Row field names must be strings")
            if (
                key in self._column_indexes
                and key != self.row_key
                and not isinstance(value, _SCALARS)
            ):
                raise TypeError(f"Column {key!r} requires a scalar value")
        return deepcopy(dict(values))


def contiguous_ranges(positions: list[int]) -> Iterable[tuple[int, int]]:
    """Yield inclusive ranges from sorted, distinct row or column positions."""
    if not positions:
        return
    first = last = positions[0]
    for position in positions[1:]:
        if position != last + 1:
            yield first, last
            first = position
        last = position
    yield first, last


def _same_value(old: Any, new: Any) -> bool:
    if old is new:
        return True
    if type(old) is not type(new) or not isinstance(old, _SCALARS):
        return False
    # String conversions retain distinctions such as datetime offsets and decimal precision.
    return repr(old) == repr(new)


_ALIGNMENTS = {
    "left": Qt.AlignmentFlag.AlignLeft,
    "center": Qt.AlignmentFlag.AlignHCenter,
    "right": Qt.AlignmentFlag.AlignRight,
}


def _column_alignment(column: ColumnConfig) -> int:
    alignment = column.alignment or ("right" if column.type in NUMERIC_TYPES else "left")
    return int(_ALIGNMENTS[alignment] | Qt.AlignmentFlag.AlignVCenter)
