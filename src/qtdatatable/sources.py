"""Explicit page requests, deterministic SQLite ordering and worker exports."""

from collections import OrderedDict
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import CancelledError
from contextlib import closing
from copy import deepcopy
from dataclasses import dataclass, replace
from datetime import date
from decimal import Decimal
from threading import Event, Thread
from typing import TYPE_CHECKING, Any, Literal, Protocol

from PySide6.QtCore import QObject, QSignalBlocker, Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from .controls import ChoiceBox
from .database import Factory
from .exporters import ExportPath, write_csv
from .filters import Expression, FilterGroup, date_bounds
from .model import RowData

if TYPE_CHECKING:
    from .table import DataTable


@dataclass(frozen=True, slots=True)
class PageRequest:
    """Zero-based page, global query and priority-ordered (key, ascending) pairs."""

    page: int = 0
    size: int = 100
    search: str = ""
    filters: tuple[Expression, ...] = ()
    sort: tuple[tuple[str, bool], ...] = ()
    totals: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (
            type(self.page) is not int
            or self.page < 0
            or type(self.size) is not int
            or self.size < 1
        ):
            raise ValueError("Invalid page or size")
        if not isinstance(self.search, str) or any(type(asc) is not bool for _, asc in self.sort):
            raise ValueError("Invalid search or sort")


@dataclass(frozen=True, slots=True)
class Page:
    """Owned records, filtered count and requested totals over all matches."""

    rows: Sequence[RowData]
    count: int
    totals: Mapping[str, Any]


class DataSource(Protocol):
    """Implement in a worker. Raise on failure and honour the cancellation event."""

    def fetch_page(self, request: PageRequest, cancelled: Event) -> Page: ...


def _identifier(name: str) -> str:
    if not name or not name.isidentifier():
        raise ValueError("Use simple table and field identifiers")
    return '"' + name + '"'


class SQLiteSource:
    """Query one SQLite table using a fixed public-to-database field map."""

    def __init__(
        self,
        factory: Factory,
        table: str,
        fields: Mapping[str, str],
        *,
        row_key: str,
        search_columns: Sequence[str] | None = None,
    ) -> None:
        self.factory = factory
        self.table = _identifier(table)
        self.fields = {key: _identifier(name) for key, name in fields.items()}
        self.key = row_key
        self.search = tuple(fields if search_columns is None else search_columns)
        if row_key not in fields or set(self.search) - fields.keys():
            raise ValueError("Unknown ID or search column")

    def fetch_page(self, request: PageRequest, cancelled: Event) -> Page:
        """Bind filter values and pagination. Break equal sort keys by stable ID."""
        if cancelled.is_set():
            raise CancelledError()
        fields = self.fields
        params: list[Any] = []

        def bind(value: Any) -> str:
            params.append(str(value) if isinstance(value, (date, Decimal)) else value)
            return "?"

        def text(field: str, value: Any) -> str:
            return f"instr(qdt_fold({field}), {bind(str(value).casefold())}) > 0"

        def clause(expr: Expression) -> str:
            if isinstance(expr, FilterGroup):
                if expr.mode not in ("and", "or") or not expr.items:
                    raise ValueError("Invalid group")
                return (
                    "("
                    + (" AND " if expr.mode == "and" else " OR ").join(map(clause, expr.items))
                    + ")"
                )
            field = fields[expr.key]
            value = expr.value
            if expr.op == "null" and type(value) is bool:
                return field + (" IS NULL" if value else " IS NOT NULL")
            if expr.op == "exact":
                return field + " IS " + bind(value)
            if expr.op == "contains":
                return text(field, value)
            if expr.op == "in":
                return "(" + (" OR ".join(field + " IS " + bind(v) for v in value) or "0") + ")"
            if expr.op in ("range", "last_days"):
                lo, hi = date_bounds(value) if expr.op == "last_days" else (value, expr.maximum)
                if expr.op == "last_days":
                    field = f"date({field})"
                if lo is None and hi is None:
                    raise ValueError("Range requires a bound")
                return (
                    "("
                    + " AND ".join(
                        field + op + bind(v) for op, v in ((">=", lo), ("<=", hi)) if v is not None
                    )
                    + ")"
                )
            raise ValueError("Unsupported predicate")

        tests = [clause(f) for f in request.filters]
        if request.search:
            tests.append(
                "("
                + (" OR ".join(text(fields[k], request.search) for k in self.search) or "0")
                + ")"
            )
        base = f" FROM {self.table}" + (" WHERE " + " AND ".join(tests) if tests else "")
        ordering = [fields[k] + (" ASC" if asc else " DESC") for k, asc in request.sort]
        if self.key not in dict(request.sort):
            ordering.append(fields[self.key])
        summary = ", ".join(["count(*)", *(f"sum({fields[k]})" for k in request.totals)])
        query = (
            "SELECT "
            + ", ".join(fields.values())
            + base
            + " ORDER BY "
            + ", ".join(ordering)
            + " LIMIT ? OFFSET ?"
        )
        with closing(self.factory()) as db:
            db.create_function("qdt_fold", 1, lambda v: None if v is None else str(v).casefold())
            db.set_progress_handler(lambda: int(cancelled.is_set()), 1000)
            db.execute("BEGIN")
            count, *totals = db.execute("SELECT " + summary + base, params).fetchone()
            rows = [
                dict(zip(fields, row, strict=True))
                for row in db.execute(query, (*params, request.size, request.page * request.size))
            ]
            return Page(rows, count, dict(zip(request.totals, totals, strict=True)))


def _validate_page(page: Page, request: PageRequest) -> None:
    if type(page.count) is not int or page.count < 0:
        raise ValueError("Invalid source count")
    expected = min(request.size, max(0, page.count - request.page * request.size))
    if len(page.rows) != expected:
        raise ValueError(f"Page {request.page} returned {len(page.rows)} rows, expected {expected}")


def iter_matching(source: DataSource, request: PageRequest, cancelled: Event) -> Iterable[RowData]:
    """Stream every matching page in order from page zero, independently of selection."""
    number = 0
    total = None
    while not cancelled.is_set():
        current = replace(request, page=number)
        page = source.fetch_page(current, cancelled)
        if cancelled.is_set():
            raise CancelledError()
        _validate_page(page, current)
        if total is not None and page.count != total:
            raise ValueError("The matching count changed during export")
        total = page.count
        for row in page.rows:
            if cancelled.is_set():
                raise CancelledError()
            yield row
        number += 1
        if number * request.size >= page.count:
            return
    raise CancelledError()


class _ExportSignals(QObject):
    progress = Signal(int)
    finished = Signal(object)


class PageController(QObject):
    """Manage explicit read-only pages. Widget operations and selection refer to one page."""

    export_progress = Signal(int)
    export_finished = Signal(object)
    page_changed = Signal(object)

    def __init__(
        self,
        table: "DataTable",
        source: DataSource,
        *,
        page_size: int = 100,
        cache_pages: int = 3,
        on_error: Callable[[Exception], None] | None = None,
    ) -> None:
        table._model.check_thread()
        if table._model.row_key is None:
            raise ValueError("Paged tables require row_key")
        if type(cache_pages) is not int or cache_pages < 0:
            raise ValueError("Invalid cache size")
        super().__init__(table)
        self.table = table
        self.source = source
        self.request = PageRequest(size=page_size)
        self.current: Page | None = None
        self._awaiting_first_query = False
        self._cache: OrderedDict[int, Page] = OrderedDict()
        self._limit = cache_pages
        self._on_error = on_error
        self._pager: _Pager | None = None
        self._export_cancel = Event()
        self._signals = _ExportSignals()
        self._signals.progress.connect(self.export_progress, Qt.ConnectionType.QueuedConnection)
        self._signals.finished.connect(self.export_finished, Qt.ConnectionType.QueuedConnection)

    def load(
        self,
        request: PageRequest,
        *,
        refresh: bool = False,
        on_error: Callable[[Exception], None] | None = None,
        on_complete: Callable[[int], None] | None = None,
        on_success: Callable[[list[RowData]], None] | None = None,
    ) -> Thread:
        """Request a page asynchronously. Reject navigation over pending local changes."""
        self.table._model.check_thread()
        if self.table.has_changes():
            raise ValueError("Accept or revert pending changes before paging")
        reset_cache = refresh or replace(request, page=0) != replace(self.request, page=0)
        request = deepcopy(request)
        source = self.source
        cached = None if reset_cache else self._cache.get(request.page)
        result: list[Page] = []
        cancel = Event()

        def fetch() -> Iterable[RowData]:
            page = cached or source.fetch_page(request, cancel)
            _validate_page(page, request)
            result.append(page)
            return page.rows

        def done(count: int) -> None:
            page = result[0]
            # Publish query and rows together. A failed or superseded load never
            # changes the query used for navigation or a matching export.
            self.request = request
            if reset_cache:
                self._cache.clear()
            self._cache[request.page] = deepcopy(page)
            self._cache.move_to_end(request.page)
            while len(self._cache) > self._limit:
                self._cache.popitem(last=False)
            self.current = page
            self._awaiting_first_query = False
            self.page_changed.emit(page)
            if on_complete and self.table._active_pages is self:
                on_complete(count)

        # Until a scoped load succeeds there is no displayed query to fall
        # back to. Exporting the default request would include every row.
        if self.current is None and (request.search or request.filters):
            self._awaiting_first_query = True
        return self.table.load_async(
            fetch,
            on_complete=done,
            on_error=on_error if on_error is not None else self._on_error,
            on_success=on_success,
            conflict_policy="report",
            _cancel=cancel,
            _page_controller=self,
        )

    def go_to(self, page: int) -> Thread:
        """Navigate without changing the current query."""
        return self.load(replace(self.request, page=page))

    def show_pagination(
        self,
        page_sizes: Sequence[int] | None = (25, 50, 100, 250),
        *,
        show_navigation: bool = True,
        show_count: bool = True,
        show_refresh: bool = False,
    ) -> None:
        """Choose which paging controls to show. None hides the page-size picker."""
        self.table._model.check_thread()
        if page_sizes is not None and (
            not page_sizes or any(type(n) is not int or n < 1 for n in page_sizes)
        ):
            raise ValueError("Provide positive integer page sizes")
        if self._pager is None:
            self._pager = _Pager(self)
        self._pager.sizes = tuple(page_sizes or ())
        self._pager.size_box.setVisible(page_sizes is not None)
        self._pager.summary.setVisible(show_count)
        self._pager.previous.setVisible(show_navigation)
        self._pager.next.setVisible(show_navigation)
        self._pager.refresh.setVisible(show_refresh)
        self._pager.update_controls()
        self._pager.setVisible(bool(page_sizes or show_navigation or show_count or show_refresh))

    def hide_pagination(self) -> None:
        """Hide the navigation controls without changing the loaded page."""
        self.table._model.check_thread()
        if self._pager:
            self._pager.hide()

    def refresh(self) -> Thread:
        """Discard cached pages and reload the current request."""
        return self.load(self.request, refresh=True)

    def cancel(self) -> None:
        """Cancel the table load, including any pending source request."""
        self.table._model.check_thread()
        if self.table._active_pages is self:
            self.table.cancel_load()

    def cancel_export(self) -> None:
        """Request cancellation of a streaming export."""
        self._export_cancel.set()

    def export_csv(
        self, path: ExportPath, *, scope: Literal["matching", "page", "selected"]
    ) -> Thread:
        """Write raw visible fields atomically. A first scoped query must succeed before export."""
        self.table._model.check_thread()
        if scope not in ("matching", "page", "selected"):
            raise ValueError("Invalid export scope")
        if scope == "matching" and self._awaiting_first_query:
            raise ValueError("Load a page successfully before exporting matching rows")
        if hasattr(self, "_worker") and self._worker.is_alive():
            raise RuntimeError("Export already running")
        source = self.source
        request = deepcopy(self.request)
        keys = self.table.get_column_keys(visible=True)
        headings = [self.table._proxy.columns[k].title or k for k in keys]
        cancel = self._export_cancel = Event()
        self.destroyed.connect(cancel.set)
        signals = self._signals
        rows = (
            iter_matching(source, request, cancel)
            if scope == "matching"
            else self.table.get_selected_rows()
            if scope == "selected"
            else self.table.get_data()
        )

        def values() -> Iterable[list[Any]]:
            count = 0
            for count, row in enumerate(rows, 1):
                yield [row.get(k) for k in keys]
                if count % request.size == 0:
                    signals.progress.emit(count)
            if count % request.size:
                signals.progress.emit(count)

        def write() -> None:
            try:
                write_csv(path, headings, values(), cancelled=cancel.is_set)
            except Exception as error:
                signals.finished.emit(error)
            else:
                signals.finished.emit(None)

        self._worker: Thread = Thread(target=write, daemon=True)
        self._worker.start()
        return self._worker


class _Pager(QWidget):
    def __init__(self, pages: PageController) -> None:
        super().__init__(pages.table)
        self.pages = pages
        self.sizes: tuple[int, ...] = ()
        layout = QHBoxLayout(self)
        self.summary = QLabel(self)
        layout.addWidget(self.summary)
        layout.addStretch()
        self.size_box = ChoiceBox(self)
        self.size_box.setAccessibleName(self.tr("Rows per page"))
        self.size_box.activated.connect(self.resize_page)
        layout.addWidget(self.size_box)
        self.refresh = QPushButton(self.tr("Refresh"), self)
        self.refresh.clicked.connect(pages.refresh)
        layout.addWidget(self.refresh)
        self.previous = QPushButton(self.tr("Previous"), self)
        self.next = QPushButton(self.tr("Next"), self)
        self.previous.clicked.connect(lambda: pages.go_to(pages.request.page - 1))
        self.next.clicked.connect(lambda: pages.go_to(pages.request.page + 1))
        layout.addWidget(self.previous)
        layout.addWidget(self.next)
        outer = pages.table.layout()
        assert isinstance(outer, QVBoxLayout)
        outer.addWidget(self)
        pages.page_changed.connect(self.update_controls)
        pages.table.changes_changed.connect(self.update_controls)
        pages.table._loading_changed.connect(self.update_controls)

    def resize_page(self, index: int) -> None:
        size = self.size_box.itemData(index)
        if size != self.pages.request.size:
            self.pages.load(replace(self.pages.request, page=0, size=size))

    def update_controls(self) -> None:
        page = self.pages.current
        request = self.pages.request
        table = self.pages.table
        enabled = page is not None and table._loads.request is None and not table.has_changes()
        count = page.count if page else 0
        pages = (count + request.size - 1) // request.size
        self.summary.setText(
            self.tr("Page {number:,} of {pages:,} · {count:,} rows").format(
                number=request.page + 1 if pages else 0, pages=pages, count=count
            )
            if page
            else self.tr("No page loaded")
        )
        self.previous.setEnabled(enabled and request.page > 0)
        self.next.setEnabled(enabled and request.page + 1 < pages)
        self.refresh.setEnabled(table._loads.request is None and not table.has_changes())
        self.size_box.setEnabled(enabled)
        with QSignalBlocker(self.size_box):
            self.size_box.clear()
            for size in sorted({*self.sizes, request.size}):
                self.size_box.addItem(self.tr("{size} per page").format(size=size), size)
            self.size_box.setCurrentIndex(self.size_box.findData(request.size))
