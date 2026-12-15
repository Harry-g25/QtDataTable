"""Filter the ordered Qt model while keeping row identity in the source."""

from collections.abc import Iterable, Iterator, Sequence
from copy import deepcopy
from datetime import date
from decimal import getcontext
from locale import LC_TIME, setlocale
from sys import getsizeof
from typing import Any

from PySide6.QtCore import QModelIndex, QObject, QSortFilterProxyModel, Qt, Signal

from .columns import ColumnConfig
from .filters import Expression, Filter, Predicate, compile_filter, needs_display
from .filters import contains as _contains
from .filters import exact_match as _exact_match
from .filters import uses_formatter as _uses_formatter
from .formatters import format_value
from .model import DataTableModel, Index, RowId
from .order import RowOrderModel

_SEARCH_CACHE_BUDGET = 32 * 1024**2
_SEARCH_SEPARATOR = "\0"


class DataTableProxyModel(QSortFilterProxyModel):
    view_changed = Signal()

    def __init__(
        self,
        model: DataTableModel,
        parent: QObject | None = None,
        *,
        search_columns: Sequence[str] | None = None,
        search_cache_bytes: int = _SEARCH_CACHE_BUDGET,
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._query = ""
        self.query_text = ""
        self.columns = {c.key: c for c in model.columns}
        if type(search_cache_bytes) is not int or search_cache_bytes < 0:
            raise ValueError("search_cache_bytes must be a non-negative integer")
        if search_columns is not None:
            if isinstance(search_columns, (str, bytes)) or not isinstance(search_columns, Sequence):
                raise TypeError("search_columns must be a sequence of column keys")
            if (
                len(set(search_columns)) != len(search_columns)
                or set(search_columns) - self.columns.keys()
            ):
                raise ValueError("Unknown or duplicate search column")
        self._budget = search_cache_bytes
        self._formatted: dict[tuple[str, Any], str] = {}
        self._search_fields = tuple(
            (column.key, column if _uses_formatter(column) else None)
            for column in model.columns
            if column.searchable and (search_columns is None or column.key in search_columns)
        )
        self.filters: list[Expression] = []
        self._tests: list[Predicate] = []
        self._matches: set[RowId] | None = None
        self._match_revision = -1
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
        self.view_changed.emit()

    def set_orders(self, orders: tuple[tuple[int, Qt.SortOrder], ...]) -> None:
        self._sort_column, self._sort_order = (
            orders[0] if orders else (-1, Qt.SortOrder.AscendingOrder)
        )
        self._ordering.set_orders(orders)
        self.view_changed.emit()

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

    def set_query(self, query: str, matches: set[RowId] | None = None) -> None:
        self.query_text = query
        query = query.casefold()
        previous = self._search_context
        self._refresh_search_context()
        if query != self._query or previous != self._search_context or matches is not None:
            self.beginFilterChange()
            self._query = query
            self._matches = matches
            self._match_revision = self._model.revision
            self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
        self.view_changed.emit()

    def set_filters(self, filters: Sequence[Expression], *, clear_search: bool = False) -> None:
        expressions = deepcopy(list(filters))
        tests = [compile_filter(f, self.columns) for f in expressions]
        self._refresh_search_context()
        self.beginFilterChange()
        self.filters = expressions
        self._tests = tests
        if clear_search:
            self._query = self.query_text = ""
            self._matches = None
        self.endFilterChange(QSortFilterProxyModel.Direction.Rows)
        self.view_changed.emit()

    def change_filter(self, key: str, expr: Expression | None) -> None:
        remaining = [f for f in self.filters if not isinstance(f, Filter) or f.key != key]
        if expr is not None:
            remaining.append(expr)
        self.set_filters(remaining)

    def set_filter(self, column: ColumnConfig, value: Any, *, contains: bool) -> None:
        self.change_filter(
            column.key,
            None
            if value is None
            else Filter(column.key, "contains" if contains else "exact", value),
        )

    def set_null_filter(self, column: ColumnConfig, *, is_null: bool) -> None:
        self.change_filter(column.key, Filter(column.key, "null", is_null))

    def set_range_filter(self, column: ColumnConfig, minimum: Any, maximum: Any) -> None:
        self.change_filter(column.key, Filter(column.key, "range", minimum, maximum))

    def filter_count(self) -> int:
        return len(self.filters)

    def filter_input(self, key: str) -> tuple[str, str, str]:
        for active in self.filters:
            if isinstance(active, Filter) and active.key == key:
                if active.op in ("exact", "contains"):
                    return str(active.value), active.op, "Filter value"
                if active.op == "range":
                    if active.maximum is None:
                        return str(active.value), "min", "Minimum"
                    if active.value is None:
                        return str(active.maximum), "max", "Maximum"
                return "", "contains", f"{active.op.title()} filter active"
        return "", "contains", "Filter value"

    def clear_filters(self) -> None:
        self.set_filters([])

    def clear_query_and_filters(self) -> None:
        self.set_filters([], clear_search=True)

    def filterAcceptsRow(self, source_row: int, source_parent: Index) -> bool:
        if not self._query and not self._tests:
            return True
        row = self._ordering.source_row(source_row)
        if self._tests:
            fields = self._model.fields_at(row)
            for test in self._tests:
                if not test(fields):
                    return False
        if self._matches is not None and self._match_revision == self._model.revision:
            return self._model.stored_id(row) in self._matches
        return not self._query or self._search_row(row)

    def search_snapshot(self, rows: range) -> tuple[tuple[RowId, tuple[str, ...]], ...]:
        # Run application formatters on the GUI thread and share only immutable text.
        def cells(row: int) -> Iterator[str]:
            for key, column in self._search_fields:
                value = self._model.value_at(row, key)
                if value is not None:
                    yield str(value)
                    if column is not None and needs_display(value, column):
                        yield format_value(value, column)

        return tuple((self._model.id_at(i), tuple(cells(i))) for i in rows)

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
        collect = self._search_cache_bytes < self._budget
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
            if column is not None and needs_display(value, column):
                cacheable = (
                    collect
                    and column.formatter is None
                    and (
                        (column.type == "date" and type(value) is date)
                        or (column.type == "badge" and type(value) is str)
                    )
                )
                token = (key, value)
                formatted = self._formatted.get(token) if cacheable else None
                if formatted is None:
                    formatted = format_value(value, column).casefold()
                    if cacheable and len(self._formatted) < 1024:
                        cost = _cache_size(formatted) + getsizeof(value) + 64
                        if self._search_cache_bytes + cost <= self._budget:
                            self._formatted[token] = formatted
                            self._search_cache_bytes += cost
                if query in formatted:
                    return True
                if collect and formatted != raw:
                    texts.append(formatted)
        if collect:
            corpus = _SEARCH_SEPARATOR.join(texts)
            size = _cache_size(corpus)
            if self._search_cache_bytes + size <= self._budget:
                self._search_cache[ident] = corpus
                self._search_cache_bytes += size
        return False

    def _refresh_search_context(self) -> None:
        context = getcontext().rounding, setlocale(LC_TIME)
        if self._search_context != context:
            self._clear_search_cache()
            self._search_context = context

    def _clear_search_cache(self) -> None:
        self._formatted.clear()
        self._matches = None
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
