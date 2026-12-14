"""A reusable QWidget that configures a model-backed Qt table."""

import csv
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from copy import deepcopy
from datetime import date
from decimal import Decimal
from io import StringIO
from threading import Event, Thread
from typing import Any, Literal

from PySide6.QtCore import (
    QItemSelection,
    QItemSelectionModel,
    QMetaMethod,
    QModelIndex,
    QPoint,
    QSignalBlocker,
    Qt,
    QThread,
    QTimer,
    Signal,
    Slot,
)
from PySide6.QtGui import QAction, QKeySequence, QResizeEvent
from PySide6.QtWidgets import (
    QAbstractItemDelegate,
    QAbstractItemView,
    QApplication,
    QBoxLayout,
    QComboBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMenu,
    QPushButton,
    QSizePolicy,
    QTableView,
    QToolTip,
    QVBoxLayout,
    QWidget,
)

from .columns import (
    ColumnConfig,
    ColumnDefinition,
    ColumnLayout,
    ColumnLayoutEntry,
    normalize_columns,
)
from .delegates import DataTableDelegate
from .editing import parse_input
from .exporters import ExportPath, ExportSnapshot, write_csv, write_excel
from .formatters import format_value
from .loading import (
    FetchRows,
    LoadError,
    LoadRequest,
    LoadResult,
    LoadSignals,
    LoadState,
    LoadSuccess,
    run_load,
)
from .model import DataTableModel, RowData, RowId, RowInput, contiguous_ranges
from .proxy import DataTableProxyModel
from .themes import ThemeConfig, ThemeManager, ThemeName
from .view import TableView


class DataTable(QWidget):
    """Display rows using a simple column and data configuration."""

    row_clicked = Signal(object, object)
    row_double_clicked = Signal(object, object)
    selection_changed = Signal(object, object)
    selection_ids_changed = Signal(object)
    data_changed = Signal(object, str, object, object)
    edit_rejected = Signal(object, str, str)

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        columns: Sequence[ColumnDefinition],
        data: Iterable[RowInput] = (),
        row_key: str | None = None,
        searchable: bool = True,
        sortable: bool = True,
        filterable: bool = False,
        selectable: bool = True,
        selection_mode: Literal["single", "multiple"] = "single",
        editable: bool = False,
        theme: ThemeName | ThemeConfig = "auto",
        show_row_numbers: bool = False,
        alternating_rows: bool = False,
        row_height: int | None = None,
        accessible_name: str = "Data table",
        show_row_count: bool = False,
        column_menu: bool = True,
        movable_columns: bool = False,
        stretch_columns: bool = False,
        collapse_filters_at: int | None = None,
    ) -> None:
        app = QApplication.instance()
        if app is not None and QThread.currentThread() != app.thread():
            raise RuntimeError("DataTable must be created on the GUI thread")
        super().__init__(parent)
        self._loads = LoadState()
        self._load_signals = LoadSignals()
        self._load_signals.completed.connect(self._finish_load, Qt.ConnectionType.QueuedConnection)
        self.destroyed.connect(self._loads.invalidate, Qt.ConnectionType.DirectConnection)
        self._columns = normalize_columns(columns)
        self._column_indexes = {column.key: index for index, column in enumerate(self._columns)}
        if row_height is not None and (type(row_height) is not int or row_height < 1):
            raise ValueError("row_height must be a positive integer")
        if selection_mode not in ("single", "multiple"):
            raise ValueError("selection_mode must be 'single' or 'multiple'")
        for name, flag in (
            ("searchable", searchable),
            ("sortable", sortable),
            ("filterable", filterable),
            ("selectable", selectable),
            ("editable", editable),
            ("show_row_numbers", show_row_numbers),
            ("alternating_rows", alternating_rows),
            ("show_row_count", show_row_count),
            ("column_menu", column_menu),
            ("movable_columns", movable_columns),
            ("stretch_columns", stretch_columns),
        ):
            if type(flag) is not bool:
                raise TypeError(f"{name} must be a bool")
        if not isinstance(accessible_name, str):
            raise TypeError("accessible_name must be a string")
        if collapse_filters_at is not None and (
            type(collapse_filters_at) is not int or collapse_filters_at < 1
        ):
            raise ValueError("collapse_filters_at must be a positive integer or None")

        self._model = DataTableModel(self._columns, row_key, self, editable=editable)
        self._model.replace_rows(data)
        self._model.value_changed.connect(self.data_changed)
        self._model.edit_rejected.connect(self._on_edit_rejected)
        self._proxy = DataTableProxyModel(self._model, self)
        self._view = TableView(self._columns, self)
        self._column_delegates: dict[int, QAbstractItemDelegate] = {}
        self._view.setAccessibleName(accessible_name)
        self._view.setModel(self._proxy)
        self._view.setWordWrap(False)
        self._view.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._view.setAlternatingRowColors(alternating_rows)
        self._view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._view.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        selection_modes = QAbstractItemView.SelectionMode
        self._view.setSelectionMode(
            {
                "single": selection_modes.SingleSelection,
                "multiple": selection_modes.ExtendedSelection,
            }[selection_mode]
            if selectable
            else selection_modes.NoSelection
        )
        triggers = QAbstractItemView.EditTrigger
        self._view.setEditTriggers(
            triggers.DoubleClicked | triggers.EditKeyPressed
            if any(self._model.editable_columns)
            else triggers.NoEditTriggers
        )
        self.setFocusProxy(self._view)
        self._view.clicked.connect(self._on_click)
        self._view.doubleClicked.connect(self._on_double_click)
        self._selected_ids: frozenset[RowId] = frozenset()
        self._view.selectionModel().selectionChanged.connect(self._on_selection_change)
        self._proxy.modelReset.connect(self._on_selection_change)
        self._proxy.layoutChanged.connect(self._on_selection_change)

        vertical = self._view.verticalHeader()
        vertical.setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        vertical.setMinimumSectionSize(1)
        vertical.setVisible(show_row_numbers)
        header = self._view.horizontalHeader()
        header.setMinimumSectionSize(1)
        header.setSectionsClickable(sortable)
        header.setSectionsMovable(movable_columns)
        header.setHighlightSections(False)
        header.sectionClicked.connect(self._on_header_click)
        self._view.configure_columns(stretch_columns=stretch_columns)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self._search_input: QLineEdit | None = None
        self._filter_input: QLineEdit | None = None
        self._filter_panel: QWidget | None = None
        self._collapse_filters_at = collapse_filters_at
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._apply_search)
        if searchable:
            self._search_input = QLineEdit(self)
            self._search_input.setPlaceholderText("Search rows")
            self._search_input.setAccessibleName("Search rows")
            self._search_input.setClearButtonEnabled(True)
            self._search_input.textChanged.connect(self._queue_search)
            self._search_input.returnPressed.connect(self._apply_search)
            layout.addWidget(self._search_input)
        if filterable and any(column.filterable for column in self._columns):
            self._add_filter_bar(layout)
        layout.addWidget(self._view)
        self._status_state: Literal["ready", "loading", "error"] = "ready"
        self._status_message: str | None = None
        self._show_row_count = show_row_count
        self._add_status_bar(layout)
        if column_menu:
            self._install_column_actions(sortable)
        self._theme = ThemeManager(self, self._view, theme, row_height)
        delegate = DataTableDelegate(self._model, self._proxy, self._theme, self._view)
        delegate.edit_feedback.connect(self._show_edit_feedback)
        self._view.setItemDelegate(delegate)

    def _add_status_bar(self, layout: QVBoxLayout) -> None:
        self._edit_error = QLabel(self)
        self._edit_error.setTextFormat(Qt.TextFormat.PlainText)
        self._edit_error.setWordWrap(True)
        self._edit_error.setProperty("error", True)
        self._edit_error.hide()
        layout.addWidget(self._edit_error)
        self._status_bar = QWidget(self)
        status_layout = QHBoxLayout(self._status_bar)
        status_layout.setContentsMargins(0, 0, 0, 0)
        self._status_label = QLabel(self._status_bar)
        self._status_label.setTextFormat(Qt.TextFormat.PlainText)
        self._status_label.setWordWrap(True)
        status_layout.addWidget(self._status_label, 1)
        self._clear_matching = QPushButton("Clear search and filters", self._status_bar)
        self._clear_matching.clicked.connect(self.clear_search_and_filters)
        status_layout.addWidget(self._clear_matching)
        layout.addWidget(self._status_bar)
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._refresh_status)
        for signal in (
            self._proxy.rowsInserted,
            self._proxy.rowsRemoved,
            self._proxy.modelReset,
            self._proxy.layoutChanged,
        ):
            signal.connect(self._schedule_status)
        self._refresh_status()

    def _schedule_status(self) -> None:
        if not self._status_timer.isActive():
            self._status_timer.start(0)

    def _refresh_status(self) -> None:
        total = self._model.rowCount()
        matching = self._proxy.rowCount()
        no_matches = self._status_state == "ready" and total > 0 and matching == 0
        message = ""
        if self._status_state == "loading":
            message = self._status_message or "Loading records…"
        elif self._status_state == "error":
            message = self._status_message or "Unable to load records"
        elif no_matches:
            message = "No matching rows"
        elif total == 0:
            message = "No records"
        elif self._show_row_count:
            message = f"{matching:,} of {total:,} rows"
        self._status_label.setText(message)
        self._clear_matching.setVisible(no_matches)
        self._status_bar.setVisible(bool(message))

    def set_status(
        self, state: Literal["ready", "loading", "error"] = "ready", *, message: str | None = None
    ) -> None:
        """Show loading or error feedback while keeping the displayed rows."""
        self._model.check_thread()
        if state not in ("ready", "loading", "error"):
            raise ValueError("state must be 'ready', 'loading' or 'error'")
        if message is not None and not isinstance(message, str):
            raise TypeError("message must be a string or None")
        self._status_state = state
        self._status_message = message
        self._refresh_status()

    def clear_search_and_filters(self) -> None:
        """Clear the search (including pending input) and all filters in one pass."""
        self._model.check_thread()
        self._search_timer.stop()
        if self._search_input is not None:
            with QSignalBlocker(self._search_input):
                self._search_input.clear()
        self._proxy.clear_query_and_filters()
        self._refresh_filter_controls()
        self._refresh_status()

    def _install_column_actions(self, sortable: bool) -> None:
        self._interactive_sort = sortable
        header = self._view.horizontalHeader()
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._open_header_menu)
        for label, shortcut, handler in (
            ("Table actions", "Alt+Down", self._open_keyboard_menu),
            ("Copy selected rows", "Ctrl+Shift+C", self.copy_selected_rows),
        ):
            action = QAction(label, self._view)
            action.setShortcut(QKeySequence(shortcut))
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            action.triggered.connect(lambda checked=False, callback=handler: callback())
            self._view.addAction(action)

    def _open_header_menu(self, point: QPoint) -> None:
        header = self._view.horizontalHeader()
        self._open_column_menu(header.logicalIndexAt(point), header.viewport().mapToGlobal(point))

    def _open_keyboard_menu(self) -> None:
        current = self._view.currentIndex()
        point = self._view.visualRect(current).bottomLeft() if current.isValid() else QPoint()
        self._open_column_menu(current.column(), self._view.viewport().mapToGlobal(point))

    def _open_column_menu(self, index: int, position: QPoint) -> None:
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if self._interactive_sort:
            if 0 <= index < len(self._columns) and self._columns[index].sortable:
                key = self._columns[index].key
                menu.addAction("Sort ascending", lambda: self.sort_by(key))
                menu.addAction("Sort descending", lambda: self.sort_by(key, ascending=False))
            clear_sort = menu.addAction("Clear sort", self.clear_sort)
            clear_sort.setEnabled(self._proxy.sortColumn() >= 0)
        copy = menu.addAction("Copy selected rows", lambda: self.copy_selected_rows())
        copy.setEnabled(self._view.selectionModel().hasSelection())
        if 0 <= index < len(self._columns):
            stretch = menu.addAction("Stretch column")
            stretch.setCheckable(True)
            stretch.setChecked(self._view.is_stretched(index))
            stretch.toggled.connect(
                lambda checked: self.set_column_stretch(self._columns[index].key, checked)
            )
        visibility = menu.addMenu("Columns")
        shown = sum(not self._view.isColumnHidden(i) for i in range(len(self._columns)))
        for i, column in enumerate(self._columns):
            visible = not self._view.isColumnHidden(i)
            action = visibility.addAction(column.title or column.key)
            action.setCheckable(True)
            action.setChecked(visible)
            action.setEnabled(not visible or shown > 1)
            action.toggled.connect(
                lambda checked, column_key=column.key: (
                    self.show_column(column_key) if checked else self.hide_column(column_key)
                )
            )
        menu.addAction("Reset column layout", self.reset_column_layout)
        menu.popup(position)

    def copy_selected_rows(self, *, include_hidden: bool = False, formatted: bool = True) -> None:
        """Copy selected rows as tab-separated cells in displayed row and column order."""
        self._model.check_thread()
        columns = [
            self._columns[self._column_indexes[key]]
            for key in self.get_column_keys(visible=not include_hidden)
        ]
        output = StringIO(newline="")
        writer = csv.writer(output, dialect="excel-tab")
        for row in self._selected_source_rows():
            values = [self._model.value_at(row, column.key) for column in columns]
            if formatted:
                values = [
                    format_value(value, column)
                    for value, column in zip(values, columns, strict=True)
                ]
            if values:
                writer.writerow(values)
        if output.tell():
            QApplication.clipboard().setText(output.getvalue().removesuffix("\r\n"))

    def _add_filter_bar(self, layout: QVBoxLayout) -> None:
        panel = QWidget(self)
        bar = QBoxLayout(QBoxLayout.Direction.LeftToRight, panel)
        bar.setContentsMargins(0, 0, 0, 0)
        self._filter_column = QComboBox(self)
        self._filter_column.setAccessibleName("Filter column")
        for column in self._columns:
            if column.filterable:
                self._filter_column.addItem(column.title or column.key, column.key)
        self._filter_mode = QComboBox(self)
        self._filter_mode.setAccessibleName("Filter match")
        self._filter_mode.addItem("Contains", "contains")
        self._filter_mode.addItem("Equals", "exact")
        self._filter_input = QLineEdit(self)
        self._filter_input.setPlaceholderText("Filter value")
        self._filter_input.setAccessibleName("Filter value")
        apply_button = QPushButton("Apply", self)
        apply_button.setAccessibleName("Apply column filter")
        self._filter_reset = QPushButton("Reset", self)
        apply_button.clicked.connect(self._apply_filter_input)
        self._filter_input.returnPressed.connect(self._apply_filter_input)
        self._filter_reset.clicked.connect(self.clear_filters)
        self._filter_column.currentIndexChanged.connect(self._refresh_filter_controls)
        for widget in (
            self._filter_column,
            self._filter_mode,
            self._filter_input,
            apply_button,
            self._filter_reset,
        ):
            bar.addWidget(widget)
        if self._collapse_filters_at is not None:
            self._filter_toggle = QPushButton("Filters", self)
            self._filter_toggle.setCheckable(True)
            self._filter_toggle.toggled.connect(self._update_filter_layout)
            layout.addWidget(self._filter_toggle)
            panel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            self._filter_panel = panel
            self._filter_layout = bar
        bar.setStretch(2, 1)
        layout.addWidget(panel)
        self._update_filter_layout()
        self._refresh_filter_controls()

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._update_filter_layout()

    def _update_filter_layout(self) -> None:
        if self._filter_panel is None or self._collapse_filters_at is None:
            return
        narrow = self.width() < self._collapse_filters_at
        self._filter_toggle.setVisible(narrow)
        self._filter_panel.setVisible(not narrow or self._filter_toggle.isChecked())
        self._filter_layout.setDirection(
            QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight
        )
        self._filter_layout.setStretch(2, 0 if narrow else 1)

    def _refresh_filter_controls(self) -> None:
        if self._filter_input is not None:
            value, mode, placeholder = self._proxy.filter_input(self._filter_column.currentData())
            self._filter_input.setText(value)
            self._filter_input.setPlaceholderText(placeholder)
            self._filter_mode.setCurrentIndex(self._filter_mode.findData(mode))
            self._refresh_filter_count()

    def _refresh_filter_count(self) -> None:
        count = self._proxy.filter_count()
        self._filter_reset.setText(f"Reset ({count})" if count else "Reset")
        self._filter_reset.setAccessibleName(f"Reset column filters. {count} active.")
        self._filter_reset.setEnabled(bool(count))

    def _apply_filter_input(self) -> None:
        assert self._filter_input is not None
        key = self._filter_column.currentData()
        value: Any = self._filter_input.text()
        mode = self._filter_mode.currentData()
        if value and mode == "exact":
            try:
                value = parse_input(value, self._columns[self._column_indexes[key]])
            except ValueError as error:
                QToolTip.showText(
                    self._filter_input.mapToGlobal(self._filter_input.rect().bottomLeft()),
                    str(error),
                    self._filter_input,
                )
                return
        self.set_filter(key, value if value != "" else None, mode=mode)

    def _queue_search(self, text: str) -> None:
        if text:
            self._search_timer.start()
        else:
            self.clear_search()

    def _apply_search(self) -> None:
        if self._search_input is not None:
            self.search(self._search_input.text())

    def set_data(self, data: Iterable[RowInput]) -> None:
        """Supersede any pending load and replace the dataset after validating every row."""
        self._model.check_thread()
        had_load = self._loads.invalidate()
        revision = self._loads.revision
        if had_load:
            self.set_status()
        self._model.replace_rows(data)
        if had_load and self._loads.revision == revision:
            self._refresh_status()

    def load_async(
        self,
        fetch_rows: FetchRows,
        *,
        on_success: LoadSuccess | None = None,
        on_error: LoadError | None = None,
        clear_on_error: bool = False,
    ) -> Thread:
        """Fetch rows on a daemon thread and apply them via set_data on the GUI thread.

        Call on the GUI thread. The worker invokes fetch_rows without arguments
        and exhausts its iterable. Open, use and close database resources inside
        that callable or its generator. It must only return ordinary row data.

        On the GUI thread, on_success receives independent row dictionaries in
        source order, and on_error receives the fetch or validation exception.
        Existing rows stay visible during loading and on failure unless
        clear_on_error is true. Superseded loads do not call either callback.
        The returned thread is for observing the worker, whose exit can precede
        GUI delivery. Use cancel_load to cancel a request. A blocking database
        call may continue until its driver returns.
        """
        self._model.check_thread()
        if not callable(fetch_rows):
            raise TypeError("fetch_rows must be callable")
        if on_success is not None and not callable(on_success):
            raise TypeError("on_success must be callable or None")
        if on_error is not None and not callable(on_error):
            raise TypeError("on_error must be callable or None")
        if type(clear_on_error) is not bool:
            raise TypeError("clear_on_error must be a bool")

        self._loads.invalidate()
        request = LoadRequest(on_success, on_error, clear_on_error)
        self._loads.request = request
        self.set_status("loading")
        worker = Thread(
            target=run_load,
            args=(fetch_rows, request.cancelled, self._load_signals),
            name="QtDataTable loader",
            daemon=True,
        )
        try:
            worker.start()
        except RuntimeError:
            if self._loads.request is request:
                self.cancel_load()
            raise
        return worker

    def cancel_load(self) -> None:
        """Discard the pending result and restore ready status, retaining current rows.

        Call on the GUI thread. Cancellation returns immediately. A blocking
        database call may continue until its driver returns.
        """
        self._model.check_thread()
        if self._loads.invalidate():
            self.set_status()

    @Slot(object, object)
    def _finish_load(self, cancelled: Event, result: LoadResult) -> None:
        request = self._loads.request
        if request is None or request.cancelled is not cancelled:
            return

        # set_data and cancel_load consume the request. If a model notification
        # starts another operation, leave its status and callbacks in control.
        revision = self._loads.revision + 1
        error: Exception | None = None
        if isinstance(result, Exception):
            self.cancel_load()
            error = result
        else:
            try:
                self.set_data(result)
            except Exception as invalid_rows:
                error = invalid_rows

        if self._loads.revision != revision:
            return
        if error is None:
            if request.on_success is not None:
                request.on_success(self.get_data())
            return

        if request.clear_on_error:
            self.clear()
            revision += 1
            if self._loads.revision != revision:
                return
        self.set_status("error", message=str(error))
        if self._loads.revision == revision and request.on_error is not None:
            request.on_error(error)

    def get_data(self, scope: Literal["all", "visible"] = "all") -> list[RowData]:
        """Return independent row dictionaries in source or displayed order."""
        return [self._model.snapshot(row) for row in self._source_rows(scope)]

    def get_row(self, row_id: RowId) -> RowData:
        """Return an independent snapshot by stable ID, or raise KeyError."""
        self._model.check_thread()
        return self._model.snapshot(self._model.position(row_id))

    def get_row_ids(self, scope: Literal["all", "visible"] = "all") -> list[RowId]:
        """Return independent IDs in insertion order or filtered display order."""
        return [self._model.id_at(row) for row in self._source_rows(scope)]

    def has_row(self, row_id: RowId) -> bool:
        """Check for an ID in the source, including filtered-out records."""
        self._model.check_thread()
        return self._model.has_row(row_id)

    def get_cell(self, row_id: RowId, column_key: str, *, formatted: bool = False) -> Any:
        """Read a single configured field by ID as a raw copy or formatted text."""
        self._model.check_thread()
        column = self._columns[self._column_indexes[column_key]]
        value = self._model.value_at(self._model.position(row_id), column_key)
        return format_value(value, column) if formatted else deepcopy(value)

    def set_cell(self, row_id: RowId, column_key: str, value: Any) -> None:
        """Set one configured field using the same programmatic rules as update_row."""
        self._model.check_thread()
        column = self._columns[self._column_indexes[column_key]]
        self.update_row(row_id, {column.key: value})

    def get_column_values(
        self,
        column_key: str,
        scope: Literal["all", "visible"] = "all",
        *,
        formatted: bool = False,
    ) -> list[Any]:
        """Read one column in source or filtered display order without copying whole rows."""
        rows = self._source_rows(scope)
        column = self._columns[self._column_indexes[column_key]]
        values = (self._model.value_at(row, column_key) for row in rows)
        if formatted:
            return [format_value(value, column) for value in values]
        return [deepcopy(value) for value in values]

    def find_row_ids(
        self,
        column_key: str,
        value: Any,
        *,
        mode: Literal["exact", "contains"] = "exact",
        scope: Literal["all", "visible"] = "all",
    ) -> list[RowId]:
        """Find IDs without changing the view. Exact None matches missing and null cells."""
        rows = self._source_rows(scope)
        column = self._columns[self._column_indexes[column_key]]
        if mode not in ("exact", "contains"):
            raise ValueError("mode must be 'exact' or 'contains'")
        return self._proxy.matching_ids(rows, column, value, contains=mode == "contains")

    def _source_rows(self, scope: str) -> Iterable[int]:
        self._model.check_thread()
        if scope not in ("all", "visible"):
            raise ValueError("scope must be 'all' or 'visible'")
        if scope == "visible":
            return self._proxy.record_rows(range(self._proxy.rowCount()))
        return range(self._model.rowCount())

    def add_row(self, row: RowInput) -> RowId:
        """Append one row and return its stable ID."""
        return self.add_rows([row])[0]

    def add_rows(self, rows: Iterable[RowInput]) -> list[RowId]:
        """Append a batch atomically and return its IDs in input order."""
        return self._model.append_rows(rows)

    def update_row(self, row_id: RowId, changes: Mapping[str, Any]) -> None:
        """Update fields in the identified row, leaving its stable ID intact."""
        self._model.update_row(row_id, changes)

    def update_rows(self, changes: Mapping[RowId, Mapping[str, Any]]) -> None:
        """Validate all ID-to-field mappings before applying any updates."""
        self._model.update_rows(changes)

    def delete_row(self, row_id: RowId) -> None:
        """Remove the row identified by row_id. Raise KeyError for unknown IDs."""
        self._model.delete_row(row_id)

    def delete_rows(self, row_ids: Iterable[RowId]) -> None:
        """Remove known IDs in one batch, counting repeated IDs once."""
        self._model.delete_rows(row_ids)

    def clear(self) -> None:
        """Supersede any pending load and remove every row, keeping the columns."""
        self.set_data(())

    def row_count(self, visible: bool = False) -> int:
        """Return the total number of rows, or count only displayed rows."""
        self._model.check_thread()
        return self._proxy.rowCount() if visible else self._model.rowCount()

    def get_selected_rows(self) -> list[RowData]:
        """Return snapshots of selected rows in displayed order."""
        return [self._model.snapshot(row) for row in self._selected_source_rows()]

    def get_selected_ids(self) -> list[RowId]:
        """Return stable IDs of selected rows in displayed order."""
        return [self._model.id_at(row) for row in self._selected_source_rows()]

    def clear_selection(self) -> None:
        """Deselect all rows."""
        self._model.check_thread()
        self._view.clearSelection()

    def select_all(self) -> None:
        """Select all matching rows when multiple selection is enabled."""
        self._model.check_thread()
        if self._view.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection:
            self._view.selectAll()

    def select_rows(self, row_ids: Iterable[RowId], *, replace: bool = True) -> None:
        """Select a batch by ID, skipping filtered rows. Validate before changing selection."""
        self._model.check_thread()
        if type(replace) is not bool:
            raise TypeError("replace must be a bool")
        positions = map(self._model.position, row_ids)
        rows = set(self._proxy.display_rows(positions))
        mode = self._view.selectionMode()
        if mode == QAbstractItemView.SelectionMode.NoSelection:
            return
        if mode == QAbstractItemView.SelectionMode.SingleSelection:
            if len(rows) > 1:
                raise ValueError("Selecting multiple rows requires selection_mode='multiple'")
            if rows:
                replace = True
        selection = QItemSelection()
        for first, last in contiguous_ranges(sorted(rows)):
            selection.select(
                self._proxy.index(first, 0), self._proxy.index(last, len(self._columns) - 1)
            )
        flags = QItemSelectionModel.SelectionFlag
        self._view.selectionModel().select(
            selection, flags.ClearAndSelect if replace else flags.Select
        )

    def update_selected_rows(self, changes: Mapping[str, Any]) -> None:
        """Apply the same field changes to the current selection in one validated batch."""
        self.update_rows(dict.fromkeys(self.get_selected_ids(), changes))

    def delete_selected_rows(self) -> None:
        """Remove the current selection using stable IDs in one batch."""
        self.delete_rows(self.get_selected_ids())

    def _display_index(self, row_id: RowId) -> QModelIndex:
        source = self._model.index(self._model.position(row_id), 0)
        index = self._proxy.display_index(source)
        if not index.isValid():
            return index
        header = self._view.horizontalHeader()
        for visual in range(header.count()):
            column = header.logicalIndex(visual)
            if not header.isSectionHidden(column):
                return index.siblingAtColumn(column)
        return index

    def scroll_to_row(self, row_id: RowId) -> bool:
        """Scroll to an ID without changing selection. Return False if filtered out."""
        self._model.check_thread()
        index = self._display_index(row_id)
        if not index.isValid():
            return False
        self._view.scrollTo(index)
        return True

    def select_row(self, row_id: RowId) -> bool:
        """Select an existing row. Return False when filtered out or selection is disabled."""
        self._model.check_thread()
        index = self._display_index(row_id)
        mode = self._view.selectionMode()
        if not index.isValid() or mode == QAbstractItemView.SelectionMode.NoSelection:
            return False
        flags = QItemSelectionModel.SelectionFlag
        command = (
            flags.ClearAndSelect
            if mode == QAbstractItemView.SelectionMode.SingleSelection
            else flags.Select
        )
        self._view.selectionModel().setCurrentIndex(index, command | flags.Rows)
        self._view.scrollTo(index)
        return True

    def _selected_source_rows(self) -> Iterator[int]:
        self._model.check_thread()
        selection = self._view.selectionModel().selection()
        ranges = sorted(
            (span.top(), span.bottom()) for span in map(selection.at, range(selection.count()))
        )
        previous = -1
        merged = []
        for first, last in ranges:
            merged.append(range(max(first, previous + 1), last + 1))
            previous = max(previous, last)
        return self._proxy.record_rows(row for span in merged for row in span)

    def _on_selection_change(self) -> None:
        rows = list(self._selected_source_rows())
        ids = [self._model.stored_id(row) for row in rows]
        membership = frozenset(ids)
        if self._selected_ids == membership:
            return
        self._selected_ids = membership
        id_observers = self.isSignalConnected(QMetaMethod.fromSignal(self.selection_ids_changed))
        row_observers = self.isSignalConnected(QMetaMethod.fromSignal(self.selection_changed))
        if row_observers:
            self.selection_changed.emit(
                [deepcopy(ident) for ident in ids], [self._model.snapshot(row) for row in rows]
            )
        if id_observers:
            self.selection_ids_changed.emit([deepcopy(ident) for ident in ids])

    def _on_click(self, index: QModelIndex) -> None:
        if index.isValid():
            row = self._proxy.record_index(index).row()
            self.row_clicked.emit(self._model.id_at(row), self._model.snapshot(row))

    def _on_double_click(self, index: QModelIndex) -> None:
        if index.isValid():
            row = self._proxy.record_index(index).row()
            self.row_double_clicked.emit(self._model.id_at(row), self._model.snapshot(row))

    def _on_edit_rejected(self, row_id: RowId, key: str, message: str) -> None:
        self._show_edit_feedback(message)
        self.edit_rejected.emit(row_id, key, message)

    def _show_edit_feedback(self, message: str) -> None:
        self._edit_error.setText(message)
        self._edit_error.setVisible(bool(message))

    def sort_by(self, column_key: str, ascending: bool = True) -> None:
        """Sort by a sortable column and update the header indicator."""
        self._model.check_thread()
        if type(ascending) is not bool:
            raise TypeError("ascending must be a bool")
        index = self._column_indexes[column_key]
        if not self._columns[index].sortable:
            raise ValueError(f"{column_key}: column is not sortable")
        order = Qt.SortOrder.AscendingOrder if ascending else Qt.SortOrder.DescendingOrder
        self._proxy.sort(index, order)
        header = self._view.horizontalHeader()
        header.setSortIndicator(index, order)
        header.setSortIndicatorShown(True)

    def clear_sort(self) -> None:
        """Restore insertion order and hide the sort indicator."""
        self._model.check_thread()
        self._proxy.sort(-1)
        self._view.horizontalHeader().setSortIndicatorShown(False)

    def search(self, text: str) -> None:
        """Immediately apply a case-insensitive substring search, even without the search bar."""
        self._model.check_thread()
        if not isinstance(text, str):
            raise TypeError("search text must be a string")
        self._search_timer.stop()
        if self._search_input is not None:
            with QSignalBlocker(self._search_input):
                self._search_input.setText(text)
        self._proxy.set_query(text)

    def clear_search(self) -> None:
        """Leave column filters active and clear the global query."""
        self.search("")

    def set_filter(
        self, column_key: str, value: Any, *, mode: Literal["exact", "contains"] = "exact"
    ) -> None:
        """Filter a column by raw equality or case-insensitive text. None clears the filter."""
        self._model.check_thread()
        column = self._filterable_column(column_key)
        if mode not in ("exact", "contains"):
            raise ValueError("mode must be 'exact' or 'contains'")
        self._proxy.set_filter(column, value, contains=mode == "contains")
        self._sync_current_filter(column_key)

    def set_null_filter(self, column_key: str, *, is_null: bool = True) -> None:
        """Filter for missing/None values, or require any non-None value."""
        self._model.check_thread()
        if type(is_null) is not bool:
            raise TypeError("is_null must be a bool")
        self._proxy.set_null_filter(self._filterable_column(column_key), is_null=is_null)
        self._sync_current_filter(column_key)

    def set_range_filter(
        self,
        column_key: str,
        *,
        minimum: int | float | Decimal | date | None = None,
        maximum: int | float | Decimal | date | None = None,
    ) -> None:
        """Match an inclusive, optionally one-sided numeric or date/time range."""
        self._model.check_thread()
        self._proxy.set_range_filter(self._filterable_column(column_key), minimum, maximum)
        self._sync_current_filter(column_key)

    def _filterable_column(self, column_key: str) -> ColumnConfig:
        column = self._columns[self._column_indexes[column_key]]
        if not column.filterable:
            raise ValueError(f"{column_key}: column is not filterable")
        return column

    def _sync_current_filter(self, column_key: str) -> None:
        if self._filter_input is not None:
            if column_key == self._filter_column.currentData():
                self._refresh_filter_controls()
            else:
                self._refresh_filter_count()

    def clear_filters(self) -> None:
        """Remove all column filters while leaving global search active."""
        self._model.check_thread()
        self._proxy.clear_filters()
        self._refresh_filter_controls()

    def _on_header_click(self, index: int) -> None:
        column = self._columns[index]
        if column.sortable:
            ascending = (
                self._proxy.sortColumn() != index
                or self._proxy.sortOrder() == Qt.SortOrder.DescendingOrder
            )
            self.sort_by(column.key, ascending)

    def get_column_keys(self, *, visible: bool = False) -> list[str]:
        """Return keys in visual order, optionally omitting hidden columns."""
        self._model.check_thread()
        header = self._view.horizontalHeader()
        indexes = (header.logicalIndex(i) for i in range(header.count()))
        return [
            self._columns[i].key for i in indexes if not visible or not header.isSectionHidden(i)
        ]

    def is_column_visible(self, column_key: str) -> bool:
        """Return whether a column is shown in the table."""
        self._model.check_thread()
        return not self._view.isColumnHidden(self._column_indexes[column_key])

    def get_column_width(self, column_key: str) -> int:
        """Return the current width in logical pixels, or the stored width if hidden."""
        self._model.check_thread()
        return self._view.column_width(self._column_indexes[column_key])

    def hide_column(self, column_key: str) -> None:
        """Hide a column by its key."""
        self._model.check_thread()
        self._view.apply_visibility(self._column_indexes[column_key], visible=False)

    def show_column(self, column_key: str) -> None:
        """Show a column by its key."""
        self._model.check_thread()
        self._view.apply_visibility(self._column_indexes[column_key], visible=True)

    def set_column_width(self, column_key: str, width: int) -> None:
        """Set a fixed width in pixels, at or above the column's minimum."""
        self._model.check_thread()
        index = self._column_indexes[column_key]
        if type(width) is not int or width < self._columns[index].min_width:
            raise ValueError(f"{column_key}: width must be at least min_width")
        self._view.set_fixed_width(index, width)

    def set_column_stretch(self, column_key: str, enabled: bool = True) -> None:
        """Stretch one column, overriding a fixed width, or release it for manual resizing."""
        self._model.check_thread()
        if type(enabled) is not bool:
            raise TypeError("enabled must be a bool")
        self._view.set_stretch(enabled, index=self._column_indexes[column_key])

    def set_stretch_columns(self, enabled: bool = True) -> None:
        """Stretch all non-fixed columns or return stretched columns to manual resizing."""
        self._model.check_thread()
        if type(enabled) is not bool:
            raise TypeError("enabled must be a bool")
        self._view.set_stretch(enabled)

    def reset_column_layout(self) -> None:
        """Restore the original order, visibility and sizing from construction."""
        self._model.check_thread()
        self._view.reset_column_layout()

    def set_column_delegate(
        self, column_key: str, factory: Callable[[QTableView], QAbstractItemDelegate] | None
    ) -> None:
        """Install a new delegate for one stable column key, or restore the default."""
        self._model.check_thread()
        index = self._column_indexes[column_key]
        delegate = factory(self._view) if factory is not None else None
        if factory is not None and not isinstance(delegate, QAbstractItemDelegate):
            raise TypeError("factory must return a QAbstractItemDelegate")
        previous = self._column_delegates.get(index)
        if delegate is not None:
            if delegate is self._view.itemDelegate() or any(
                delegate is installed
                for i, installed in self._column_delegates.items()
                if i != index
            ):
                raise ValueError("Use a different delegate instance for each column")
            if delegate.parent() is None:
                delegate.setParent(self._view)
            elif delegate.parent() is not self._view:
                raise ValueError("The column delegate must belong to this table")
            self._column_delegates[index] = delegate
        else:
            self._column_delegates.pop(index, None)
        # Qt accepts nullptr to remove the column-specific delegate.
        self._view.setItemDelegateForColumn(index, delegate)  # type: ignore[arg-type]
        if previous is not None and previous is not delegate:
            previous.deleteLater()

    def get_column_layout(self) -> ColumnLayout:
        """Return a JSON-compatible snapshot of visual order, widths and visibility."""
        self._model.check_thread()
        return self._view.column_layout()

    def restore_column_layout(self, layout: Mapping[str, Any]) -> None:
        """Apply saved layout by key. Ignore removed columns and append new columns."""
        self._model.check_thread()
        if not isinstance(layout, Mapping):
            raise TypeError("layout must be a mapping")
        version = layout.get("version")
        if type(version) is not int or version != 1:
            raise ValueError("Unsupported column layout version")
        entries = layout.get("columns")
        if not isinstance(entries, list):
            raise TypeError("layout columns must be a list")
        known: list[ColumnLayoutEntry] = []
        seen: set[str] = set()
        for entry in entries:
            if not isinstance(entry, Mapping) or not isinstance(entry.get("key"), str):
                raise TypeError("Each layout column requires a string key")
            key = entry["key"]
            if key not in self._column_indexes:
                continue
            if key in seen:
                raise ValueError(f"Duplicate layout column: {key!r}")
            width, visible, sizing = entry.get("width"), entry.get("visible"), entry.get("sizing")
            if (
                type(width) is not int
                or width < 1
                or type(visible) is not bool
                or sizing not in ("interactive", "fixed", "stretch")
            ):
                raise ValueError(f"Invalid presentation settings for layout column {key!r}")
            known.append({"key": key, "width": width, "visible": visible, "sizing": sizing})
            seen.add(key)
        self._view.restore_column_layout(known)

    def set_theme(self, theme: ThemeName | ThemeConfig) -> None:
        """Apply a light, dark, system-following or customised theme."""
        self._model.check_thread()
        self._theme.set_theme(theme)

    def export_csv(
        self,
        path: ExportPath,
        *,
        scope: Literal["all", "visible"] = "all",
        include_hidden: bool = False,
    ) -> None:
        """Export raw cells and column headings to a UTF-8 CSV file."""
        headings, rows = self._export_data(scope, include_hidden)
        write_csv(path, headings, rows)

    def export_excel(
        self,
        path: ExportPath,
        *,
        scope: Literal["all", "visible"] = "all",
        include_hidden: bool = False,
    ) -> None:
        """Export to an XLSX workbook using the optional `excel` extra."""
        headings, rows = self._export_data(scope, include_hidden)
        write_excel(path, headings, rows)

    def get_export_snapshot(
        self, *, scope: Literal["all", "visible"] = "all", include_hidden: bool = False
    ) -> ExportSnapshot:
        """Copy export headings and raw cells on the GUI thread for worker-side writing."""
        headings, rows = self._export_data(scope, include_hidden)
        return ExportSnapshot(tuple(headings), tuple(tuple(deepcopy(row)) for row in rows))

    def _export_data(
        self, scope: str, include_hidden: bool
    ) -> tuple[list[str], Iterable[list[Any]]]:
        self._model.check_thread()
        columns = [
            column
            for index, column in enumerate(self._columns)
            if include_hidden or not self._view.isColumnHidden(index)
        ]
        headings = [column.title if column.title is not None else column.key for column in columns]
        rows = (
            [self._model.value_at(row, column.key) for column in columns]
            for row in self._source_rows(scope)
        )
        return headings, rows
