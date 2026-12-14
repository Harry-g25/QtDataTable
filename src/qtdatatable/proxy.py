"""Filter the ordered Qt model while keeping row identity in the source."""

from collections.abc import Iterable, Iterator
from copy import deepcopy
from dataclasses import dataclass
from decimal import Decimal, getcontext
from locale import LC_TIME, setlocale
from sys import getsizeof
from typing import Any

from PySide6.QtCore import QModelIndex, QObject, QSortFilterProxyModel, Qt

from .columns import ColumnConfig
from .formatters import format_value
from .model import DataTableModel, Index, RowId
from .order import RowOrderModel, SortKey, sort_key

_SEARCH_CACHE_BUDGET = 32 * 1024**2
_SEARCH_SEPARATOR = "\0"
_FILTER_SCALARS = (str, int, float, Decimal, bool)
_NO_RANGE_KEY: SortKey = (4, 0)


@dataclass(frozen=True, slots=True)
class _NullFilter:
    is_null: bool

    def accepts(self, value: Any) -> bool:
        return (value is None) == self.is_null


@dataclass(frozen=True, slots=True)
class _RangeFilter:
    minimum: SortKey | None
    maximum: SortKey | None
    group: int

    def accepts(self, value: Any) -> bool:
        key = sort_key(value, _NO_RANGE_KEY)
        return (
            key[0] == self.group
            and (self.minimum is None or key >= self.minimum)
            and (self.maximum is None or key <= self.maximum)
        )


class DataTableProxyModel(QSortFilterProxyModel):
    def __init__(self, model: DataTableModel, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._model = model
        self._query = ""
        self._search_fields = tuple(
            (column.key, column if _uses_formatter(column) else None)
            for column in model.columns
            if column.searchable
        )
        self._filters: dict[
            str, tuple[ColumnConfig, Any, str | None] | _NullFilter | _RangeFilter
        ] = {}
        self._search_cache: dict[RowId, str] = {}
        self._search_cache_bytes = 0
        self._search_context = ("", "")
        self._removed_search_ids: list[RowId] = []
        self._search_columns_set = {
            index for index, column in enumerate(model.columns) if column.searchable
        }
        model.fields_committed.connect(self._invalidate_edited_search)
        model.rowsAboutToBeRemoved.connect(self._remember_removed_search)
        model.rowsRemoved.connect(self._invalidate_removed_search)
        model.modelAboutToBeReset.connect(self._clear_search_cache)
        self._ordering = RowOrderModel(model, self)
        self.setSourceModel(self._ordering)

    def record_index(self, index: Index) -> QModelIndex:
        return self._ordering.mapToSource(self.mapToSource(index))

    def display_index(self, index: Index) -> QModelIndex:
        return self.mapFromSource(self._ordering.mapFromSource(index))

    def record_row(self, row: int) -> int:
        return self._ordering.source_row(self.mapToSource(self.index(row, 0)).row())

    def record_row_at(self, index: Index) -> int:
        return self._ordering.source_row(self.mapToSource(index).row())

    def record_rows(self, rows: Iterable[int]) -> Iterator[int]:
        if self.rowCount() == self._ordering.rowCount():
            return map(self._ordering.source_row, rows)
        return map(self.record_row, rows)

    def display_rows(self, source_rows: Iterable[int]) -> Iterator[int]:
        """Map a batch to visible positions, avoiding Qt indexes when no rows are hidden."""
        ordered = map(self._ordering.ordered_row, source_rows)
        if self.rowCount() == self._ordering.rowCount():
            return ordered
        indexes = (self.mapFromSource(self._ordering.index(row, 0)) for row in ordered)
        return (index.row() for index in indexes if index.isValid())

    def matching_ids(
        self, rows: Iterable[int], column: ColumnConfig, value: Any, *, contains: bool
    ) -> list[RowId]:
        """Look up matches over source positions without changing the live filter."""
        if contains:
            query = str(value).casefold()
            return [
                self._model.id_at(row)
                for row in rows
                if _contains(self._model.value_at(row, column.key), column, query)
            ]
        return [
            self._model.id_at(row)
            for row in rows
            if _exact_match(self._model.value_at(row, column.key), value)
        ]

    def sort(self, column: int, order: Qt.SortOrder = Qt.SortOrder.AscendingOrder) -> None:
        self._sort_column = column
        self._sort_order = order
        self._ordering.set_order(column, order)

    def sortColumn(self) -> int:
        return getattr(self, "_sort_column", -1)

    def sortOrder(self) -> Qt.SortOrder:
        return getattr(self, "_sort_order", Qt.SortOrder.AscendingOrder)

    def headerData(
        self, section: int, orientation: Qt.Orientation, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if orientation == Qt.Orientation.Vertical and role == Qt.ItemDataRole.DisplayRole:
            return section + 1 if 0 <= section < self.rowCount() else None
        return super().headerData(section, orientation, role)

    def set_query(self, query: str) -> None:
        query = query.casefold()
        if query != self._query:
            self._refresh_search_context()
            self.beginFilterChange()
            self._query = query
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def set_filter(self, column: ColumnConfig, value: Any, *, contains: bool) -> None:
        key = column.key
        if value is None and key not in self._filters:
            return
        value = deepcopy(value)
        query = str(value).casefold() if contains and value is not None else None
        previous = self._filters.get(key)
        if value is not None and isinstance(previous, tuple):
            _, old, old_query = previous
            if (query is not None and query == old_query) or (
                query is None
                and old_query is None
                and type(value) is type(old)
                and type(value) in _FILTER_SCALARS
                and repr(value) == repr(old)
            ):
                self._filters[key] = (column, value, query)
                return
        self._refresh_search_context()
        self.beginFilterChange()
        if value is None:
            del self._filters[key]
        else:
            self._filters[key] = (column, value, query)
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def set_null_filter(self, column: ColumnConfig, *, is_null: bool) -> None:
        self._set_predicate(column.key, _NullFilter(is_null))

    def set_range_filter(self, column: ColumnConfig, minimum: Any, maximum: Any) -> None:
        lower = sort_key(minimum, _NO_RANGE_KEY) if minimum is not None else None
        upper = sort_key(maximum, _NO_RANGE_KEY) if maximum is not None else None
        bounds = [key for key in (lower, upper) if key is not None]
        if not bounds or any(key[0] not in (0, 1) or key[0] != bounds[0][0] for key in bounds):
            raise ValueError("Provide at least one bound from a single numeric or date/time group")
        if lower is not None and upper is not None and lower > upper:
            raise ValueError("minimum must be less than or equal to maximum")
        self._set_predicate(column.key, _RangeFilter(lower, upper, bounds[0][0]))

    def _set_predicate(self, key: str, predicate: _NullFilter | _RangeFilter) -> None:
        if self._filters.get(key) != predicate:
            self._refresh_search_context()
            self.beginFilterChange()
            self._filters[key] = predicate
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filter_count(self) -> int:
        return len(self._filters)

    def filter_input(self, key: str) -> tuple[str, str, str]:
        active = self._filters.get(key)
        if isinstance(active, _NullFilter):
            return (
                "",
                "contains",
                "Missing values filter active"
                if active.is_null
                else "Present values filter active",
            )
        if isinstance(active, _RangeFilter):
            return "", "contains", "Range filter active"
        if active is None:
            return "", "contains", "Filter value"
        _, value, query = active
        return str(value), "contains" if query is not None else "exact", "Filter value"

    def clear_filters(self) -> None:
        if self._filters:
            self._refresh_search_context()
            self.beginFilterChange()
            self._filters.clear()
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def clear_query_and_filters(self) -> None:
        if self._query or self._filters:
            self.beginFilterChange()
            self._query = ""
            self._filters.clear()
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)

    def filterAcceptsRow(self, source_row: int, source_parent: Index) -> bool:
        if not self._query and not self._filters:
            return True
        source_row = self._ordering.source_row(source_row)
        for key, active in self._filters.items():
            value = self._model.value_at(source_row, key)
            if not isinstance(active, tuple):
                if not active.accepts(value):
                    return False
                continue
            column, expected, query = active
            if query is not None:
                if not _contains(value, column, query):
                    return False
            elif not _exact_match(value, expected):
                return False
        return not self._query or self._search_row(source_row)

    def _search_row(self, row: int) -> bool:
        query = self._query
        fields = self._model.fields_at(row)
        if _SEARCH_SEPARATOR in query:
            return any(
                _contains(fields.get(key), column, query) for key, column in self._search_fields
            )
        ident = self._model.stored_id(row)
        cached = self._search_cache.get(ident)
        if cached is not None:
            return query in cached
        collect = self._search_cache_bytes < _SEARCH_CACHE_BUDGET
        texts = []
        for key, column in self._search_fields:
            value = fields.get(key)
            if value is None:
                continue
            raw = str(value).casefold()
            if query in raw:
                return True
            if collect:
                texts.append(raw)
            if column is not None:
                formatted = format_value(value, column).casefold()
                if query in formatted:
                    return True
                if collect and formatted != raw:
                    texts.append(formatted)
        if collect:
            corpus = _SEARCH_SEPARATOR.join(texts)
            size = _cache_size(corpus)
            if self._search_cache_bytes + size <= _SEARCH_CACHE_BUDGET:
                self._search_cache[ident] = corpus
                self._search_cache_bytes += size
        return False

    def _refresh_search_context(self) -> None:
        context = getcontext().rounding, setlocale(LC_TIME)
        if self._search_context != context:
            self._clear_search_cache()
            self._search_context = context

    def _clear_search_cache(self) -> None:
        self._search_cache.clear()
        self._search_cache_bytes = 0

    def _invalidate_search_row(self, ident: RowId) -> None:
        corpus = self._search_cache.pop(ident, None)
        if corpus is not None:
            self._search_cache_bytes -= _cache_size(corpus)

    def _invalidate_edited_search(self, spans: list[tuple[int, int, int]]) -> None:
        if self._search_cache:
            self._refresh_search_context()
            for row, first, last in spans:
                if any(column in self._search_columns_set for column in range(first, last + 1)):
                    self._invalidate_search_row(self._model.stored_id(row))

    def _remember_removed_search(self, parent: QModelIndex, first: int, last: int) -> None:
        if self._query or self._search_cache:
            self._removed_search_ids = [
                self._model.stored_id(row) for row in range(first, last + 1)
            ]

    def _invalidate_removed_search(self) -> None:
        for ident in self._removed_search_ids:
            self._invalidate_search_row(ident)
        self._removed_search_ids.clear()


def _cache_size(text: str) -> int:
    # Budget the string plus an allowance for its dictionary slot.
    return getsizeof(text) + 80


def _exact_match(value: Any, expected: Any) -> bool:
    if isinstance(value, bool) != isinstance(expected, bool):
        return False
    if isinstance(value, Decimal) and value.is_nan():
        return False
    if isinstance(expected, Decimal) and expected.is_nan():
        return False
    if isinstance(value, float) and isinstance(expected, Decimal):
        return Decimal(str(value)) == expected
    if isinstance(expected, float) and isinstance(value, Decimal):
        return Decimal(str(expected)) == value
    return bool(value == expected)


def _uses_formatter(column: ColumnConfig) -> bool:
    return column.type != "text" or column.format is not None or column.formatter is not None


def _contains(value: Any, column: ColumnConfig | None, query: str) -> bool:
    if value is None:
        return False
    if query in str(value).casefold():
        return True
    return (
        column is not None
        and _uses_formatter(column)
        and query in format_value(value, column).casefold()
    )
