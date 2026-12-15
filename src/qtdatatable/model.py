"""The source model owns records, identity and insertion order."""

from bisect import bisect_right
from collections.abc import Hashable, Iterable, Iterator, Mapping, Sequence
from copy import deepcopy
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Any, TypeAlias, TypedDict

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
from .editing import parse_input, validate_value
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


class Changes(TypedDict):
    """Pending records and field names, indexed by stable ID."""

    inserted: dict[RowId, RowData]
    updated: dict[RowId, RowData]
    deleted: dict[RowId, RowData]
    original: dict[RowId, RowData]
    fields: dict[RowId, tuple[str, ...]]


_IMMUTABLE = frozenset((str, int, float, bool, Decimal, date, type(None), bytes))


def copy_row(values: Mapping[str, Any]) -> RowData:
    result = dict(values)
    for key, value in result.items():
        if type(key) is not str or (
            type(value) not in _IMMUTABLE
            and not (
                type(value) is datetime and (value.tzinfo is None or type(value.tzinfo) is timezone)
            )
        ):
            return deepcopy(result)
    return result


@dataclass(slots=True)
class PreparedRows(Iterable[RowInput]):
    schema: "RowSchema"
    records: list[_Record]
    next_id: int

    def __iter__(self) -> Iterator[RowInput]:
        return (item.data for item in self.records)


class RowSchema:
    """Immutable configuration used to prepare rows without accessing Qt."""

    def __init__(self, columns: tuple[ColumnConfig, ...], row_key: str | None) -> None:
        self.columns = columns
        self.row_key = row_key
        self._keys = tuple(c.key for c in columns)
        self._column_indexes = set(self._keys)
        self.restricted = {c.key: c.choices for c in columns if c.choices}
        pending = {c.key: c for c in columns if c.compute is not None}
        if row_key in pending:
            raise ValueError("A computed field cannot be the row key")
        self.computed: list[ColumnConfig] = []
        while pending:
            ready = [c for c in pending.values() if pending.keys().isdisjoint(c.dependencies)]
            if not ready:
                raise ValueError("Cyclic computed dependencies")
            for column in ready:
                self.computed.append(pending.pop(column.key))

    def derive(self, values: RowData, changed: set[str] | None = None) -> None:
        for column in self.computed:
            if changed is None or not changed.isdisjoint(column.dependencies):
                assert column.compute is not None
                value = column.compute(copy_row(values))
                values.update(self._copy_fields({column.key: value}))
                if changed is not None:
                    changed.add(column.key)

    def prepare(
        self, rows: Iterable[RowInput], next_id: int, existing: Mapping[RowId, int] | None = None
    ) -> "PreparedRows":
        if isinstance(rows, (str, bytes, Mapping)):
            raise TypeError("data must be an iterable of rows")
        records = []
        seen: set[RowId] = set()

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
                if row_id in seen or (existing is not None and row_id in existing):
                    raise ValueError(f"Row {index + 1}: Duplicate row ID: {row_id!r}")
                seen.add(row_id)
            self.derive(values)
            records.append(_Record(row_id, values))
        return PreparedRows(self, records, next_id)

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
            if self.restricted and key in self.restricted and value is not None:
                if value not in self.restricted[key]:
                    raise ValueError(f"{key}: choose a listed value")
            if not isinstance(key, str):
                raise TypeError("Row field names must be strings")
            if (
                key in self._column_indexes
                and key != self.row_key
                and not isinstance(value, _SCALARS)
            ):
                raise TypeError(f"Column {key!r} requires a scalar value")
        return copy_row(values)


class DataTableModel(QAbstractTableModel):
    pending_count_changed = Signal(int)
    value_edited = Signal(object, str, object, object)
    removal_batch_started = Signal(object)
    removal_batch_finished = Signal()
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
        self.schema = RowSchema(columns, row_key)
        self.revision = 0
        self.baseline: dict[RowId, _Record] = {}
        self._pending: set[RowId] = set()
        self._reported_count = 0
        self._syncing = False
        self.errors: dict[RowId, str] = {}
        self._undo: list[tuple[list[_Record], list[_Record]]] = []
        self._redo: list[tuple[list[_Record], list[_Record]]] = []
        self.columns = columns
        self.row_key = row_key
        self._keys = tuple(column.key for column in columns)
        self._column_indexes = {key: index for index, key in enumerate(self._keys)}
        self._alignments = tuple(_column_alignment(column) for column in columns)
        self.editable_columns = tuple(
            column.key != row_key
            and column.compute is None
            and column.presentation not in ("button", "link", "icon", "thumbnail")
            and (editable if column.editable is None else column.editable)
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
        if (
            role == Qt.ItemDataRole.ToolTipRole
            and self.errors
            and self.stored_id(row) in self.errors
        ):
            return self.errors[self.stored_id(row)]
        if role in (
            Qt.ItemDataRole.DisplayRole,
            Qt.ItemDataRole.ToolTipRole,
            Qt.ItemDataRole.AccessibleTextRole,
        ):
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
        if not column.choices and (value == original or (original is None and value == "")):
            return True
        try:
            self.edit_rows({record.id: {column.key: value}})
        except (TypeError, ValueError, OverflowError, ArithmeticError) as error:
            self.last_edit_error = str(error) or "Enter a valid value"
            self.errors[record.id] = self.last_edit_error
            self.edit_rejected.emit(deepcopy(record.id), column.key, self.last_edit_error)
            return False
        return True

    def edit_rows(self, changes: Mapping[RowId, RowData]) -> None:
        self.check_thread()
        prepared = []
        for ident, fields in changes.items():
            position = self.position(ident)
            parsed = {}
            for key, raw in fields.items():
                index = self._column_indexes[key]
                if not self.editable_columns[index]:
                    raise ValueError(f"{key} is read-only")
                column = self.columns[index]
                value = parse_input(raw, column)
                validate_value(value, column)
                parsed[key] = value
            candidate = self._candidate(position, parsed)
            for key in parsed:
                validator = self.columns[self._column_indexes[key]].row_validator
                if validator:
                    message = validator(candidate.data[key], copy_row(candidate.data))
                    if message is not None:
                        raise ValueError(message)
            prepared.append(candidate)
        self._commit(prepared, user=True)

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
        return copy_row(self._rows[row].data)

    def replace_rows(self, rows: Iterable[RowInput]) -> None:
        self.check_thread()
        batch = (
            rows
            if isinstance(rows, PreparedRows) and rows.schema is self.schema
            else self.schema.prepare(rows, self._next_id)
        )
        if self.row_key is None and batch.next_id - len(batch.records) != self._next_id:
            for index, record in enumerate(batch.records, self._next_id):
                record.id = index
            batch.next_id = self._next_id + len(batch.records)
        self._next_id = batch.next_id
        self._replace(batch.records)

    @property
    def next_id(self) -> int:
        return self._next_id

    def _replace(self, records: list[_Record]) -> None:
        positions = {record.id: i for i, record in enumerate(records)}
        self.beginResetModel()
        self.revision += 1
        self._rows = records
        self._positions = positions
        self._accept()
        self.endResetModel()
        self._report_pending()

    def append_rows(self, rows: Iterable[RowInput]) -> list[RowId]:
        self.check_thread()
        batch = self.schema.prepare(rows, self._next_id, self._positions)
        return self.append_prepared(batch)

    def append_prepared(self, batch: PreparedRows) -> list[RowId]:
        self.check_thread()
        self._next_id = batch.next_id
        self._append(batch.records)
        return [deepcopy(record.id) for record in batch.records]

    def append_loaded(self, batch: PreparedRows) -> None:
        self.check_thread()
        if self.row_key is None:
            for record in batch.records:
                record.id = self._next_id
                self._next_id += 1
        else:
            for record in batch.records:
                if self.has_row(record.id):
                    raise ValueError(f"Duplicate row ID: {record.id!r}")
        self._append(batch.records, loaded=True)

    def _append(self, records: list[_Record], *, loaded: bool = False) -> None:
        if not records:
            return
        start = len(self._rows)
        self.beginInsertRows(_ROOT, start, start + len(records) - 1)
        self.revision += 1
        self._undo.clear()
        self._redo.clear()
        self._rows.extend(records)
        self._positions.update((record.id, index) for index, record in enumerate(records, start))
        if loaded:
            self.baseline.update((r.id, r) for r in records)
        else:
            self._track(records)
        self.endInsertRows()
        self._report_pending()

    def sync(self, rows: Iterable[RowInput], remove_missing: bool) -> None:
        self.check_thread()
        if self.row_key is None:
            raise ValueError("sync_rows requires row_key")
        if type(remove_missing) is not bool:
            raise TypeError("remove_missing must be a bool")
        batch = self.schema.prepare(rows, self._next_id)
        existing = [r for r in batch.records if self.has_row(r.id)]
        additions = [r for r in batch.records if not self.has_row(r.id)]
        missing = self._positions.keys() - {r.id for r in existing} if remove_missing else set()
        self._syncing = True
        try:
            self._commit(existing, remember=False)
            self.delete_rows(missing)
            self._append(additions)
            if remove_missing:
                self.accept()
            else:
                # A partial refresh cannot acknowledge changes to unrelated IDs.
                for r in batch.records:
                    self.baseline[r.id] = self._rows[self.position(r.id)]
                    self._pending.discard(r.id)
                self._undo.clear()
                self._redo.clear()
        finally:
            self._syncing = False
            self._report_pending()

    def accept(self) -> None:
        self.check_thread()
        self._accept()
        self._report_pending()

    def _accept(self) -> None:
        self._pending.clear()
        self.baseline = {r.id: r for r in self._rows}
        self.errors.clear()
        self._undo.clear()
        self._redo.clear()

    def revert(self) -> None:
        self.check_thread()
        if self._positions.keys() == self.baseline.keys() and list(self._positions) == list(
            self.baseline
        ):
            self._commit(
                [r for r in self.baseline.values() if r is not self._rows[self.position(r.id)]],
                remember=False,
            )
            self.accept()
        else:
            self._replace(list(self.baseline.values()))

    def changed_fields(self, record: _Record) -> tuple[str, ...]:
        old = self.baseline.get(record.id)
        if record is old:
            return ()
        if old is None:
            return tuple(record.data)
        return tuple(
            k
            for k in dict.fromkeys((*old.data, *record.data))
            if k not in record.data
            or k not in old.data
            or not _same_value(old.data[k], record.data[k])
        )

    def _track(self, records: list[_Record]) -> None:
        for r in records:
            if r.id not in self.baseline or self.changed_fields(r):
                self._pending.add(r.id)
            else:
                self._pending.discard(r.id)

    def _report_pending(self) -> None:
        if not self._syncing and self._reported_count != len(self._pending):
            self._reported_count = len(self._pending)
            self.pending_count_changed.emit(self._reported_count)

    def pending_count(self) -> int:
        return len(self._pending)

    def dirty(self) -> bool:
        return bool(self._pending)

    def changes(self) -> Changes:
        result: Changes = {
            "inserted": {},
            "deleted": {},
            "updated": {},
            "original": {},
            "fields": {},
        }
        for r in self._rows:
            if r.id not in self.baseline:
                result["inserted"][r.id] = r.data
            elif fields := self.changed_fields(r):
                result["updated"][r.id] = r.data
                result["fields"][r.id] = fields
                result["original"][r.id] = self.baseline[r.id].data
        result["deleted"] = {
            k: v.data for k, v in self.baseline.items() if k not in self._positions
        }
        return deepcopy(result)

    def modified(self, row: int, key: str) -> bool:
        record = self._rows[row]
        old = self.baseline.get(record.id)
        return old is not record and (old is None or key in self.changed_fields(record))

    def update_row(self, row_id: RowId, changes: Mapping[str, Any]) -> None:
        self.update_rows({row_id: changes})

    def _candidate(self, position: int, changes: Mapping[str, Any]) -> _Record:
        if not isinstance(changes, Mapping):
            raise TypeError("changes must be a mapping of field names to values")
        if self.row_key is not None and self.row_key in changes:
            raise ValueError(f"The row key {self.row_key!r} is immutable")
        if any(c.key in changes for c in self.schema.computed):
            raise ValueError("Computed columns are read-only")
        old = self._rows[position]
        updates = self.schema._copy_fields(changes)
        # Keep input field order for public change events.
        values = updates | {k: v for k, v in old.data.items() if k not in updates}
        self.schema.derive(values, set(changes))
        return _Record(old.id, values)

    def update_rows(self, changes: Mapping[RowId, Mapping[str, Any]]) -> None:
        self.check_thread()
        if not isinstance(changes, Mapping):
            raise TypeError("changes must be a mapping of row IDs to field mappings")
        prepared = []
        for ident, fields in changes.items():
            try:
                prepared.append(self._candidate(self.position(ident), fields))
            except (TypeError, ValueError) as error:
                raise type(error)(f"Row ID {ident!r}: {error}") from error
        self._commit(prepared)

    def history(self, *, redo: bool) -> bool:
        self.check_thread()
        source, target = (self._redo, self._undo) if redo else (self._undo, self._redo)
        if not source:
            return False
        entry = source.pop()
        target.append(entry)
        self._commit(entry[int(redo)], remember=False)
        return True

    def _commit(self, records: list[_Record], *, user: bool = False, remember: bool = True) -> None:
        before = []
        after = []
        events: list[tuple[RowId, str, Any, Any]] = []
        spans: list[tuple[int, int, int]] = []
        for record in records:
            pos = self.position(record.id)
            old = self._rows[pos]
            keys = [
                k
                for k in dict.fromkeys((*record.data, *old.data))
                if k not in old.data
                or k not in record.data
                or not _same_value(old.data[k], record.data[k])
            ]
            if not keys:
                continue
            before.append(old)
            after.append(record)
            cols = sorted(self._column_indexes[k] for k in keys if k in self._column_indexes)
            spans.extend((pos, left, right) for left, right in contiguous_ranges(cols))
            events.extend(
                (
                    deepcopy(record.id),
                    key,
                    deepcopy(old.data.get(key)),
                    deepcopy(record.data.get(key)),
                )
                for key in keys
            )
        if not after:
            return
        self.revision += 1
        if remember:
            self._undo.append((before, after))
            del self._undo[:-100]
            self._redo.clear()
        for record in after:
            self._rows[self.position(record.id)] = record
            self.errors.pop(record.id, None)
        self._track(after)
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
        self._report_pending()
        for event in events:
            self.value_changed.emit(*event)
            if user:
                self.value_edited.emit(*event)

    def delete_row(self, row_id: RowId) -> None:
        self.delete_rows([row_id])

    def delete_rows(self, row_ids: Iterable[RowId]) -> None:
        self.check_thread()
        positions = sorted({self.position(row_id) for row_id in row_ids})
        if not positions:
            return
        self.revision += 1
        self._undo.clear()
        self._redo.clear()
        runs = list(contiguous_ranges(positions))
        if len(runs) > 1:
            self.removal_batch_started.emit(positions)
        starts = [first for first, _ in runs]
        counts = [0]
        for first, last in runs:
            counts.append(counts[-1] + last - first + 1)
        try:
            for block in reversed(range(len(runs))):
                first, last = runs[block]
                self.beginRemoveRows(_ROOT, first, last)
                for record in self._rows[first : last + 1]:
                    self.errors.pop(record.id, None)
                    if record.id in self.baseline:
                        self._pending.add(record.id)
                    else:
                        self._pending.discard(record.id)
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
            if len(runs) > 1:
                self.removal_batch_finished.emit()
        self._report_pending()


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
