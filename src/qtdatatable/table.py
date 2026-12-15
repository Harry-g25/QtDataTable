"""A reusable QWidget that configures a model-backed Qt table."""

import csv
import json
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from contextlib import closing
from copy import deepcopy
from dataclasses import replace
from datetime import date
from decimal import Decimal
from io import StringIO
from queue import Empty, Queue
from threading import Event, Thread
from typing import Any, Literal

from PySide6.QtCore import (
    QItemSelection,
    QItemSelectionModel,
    QModelIndex,
    QPoint,
    QSettings,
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
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMenu,
    QPushButton,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from . import cells
from .api import ApiPagination, JsonApiPageSource, JsonApiSource, MapRow, QueryParams
from .columns import (
    ColumnConfig,
    ColumnDefinition,
    ColumnLayout,
    ColumnLayoutEntry,
    Rule,
    normalize_columns,
)
from .controls import DEFAULT_RIBBON, Controls, RibbonItem
from .database import Converters, Factory, Params, Query, infer_columns
from .delegates import DataTableDelegate
from .exporters import ExportPath, ExportSnapshot, write_csv, write_excel
from .filters import Expression, Filter, FilterGroup, compile_filter, decode, encode
from .formatters import format_value
from .importers import append_file, read_csv, read_excel
from .loading import (
    Batch,
    ConflictPolicy,
    FetchRows,
    LoadConflictError,
    LoadError,
    LoadRequest,
    LoadResult,
    LoadSignals,
    LoadState,
    LoadSuccess,
    finish_load,
    receive_batch,
    run_load,
)
from .menus import open_column_menu, populate_columns
from .model import (
    Changes,
    DataTableModel,
    PreparedRows,
    RowData,
    RowId,
    RowInput,
    contiguous_ranges,
)
from .panels import FrozenView, GroupPanel, LoadingOverlay
from .preferences import Preferences
from .proxy import DataTableProxyModel
from .selection import selected_source_rows, selection_changed
from .sources import PageController
from .themes import ThemeConfig, ThemeManager, ThemeName
from .view import TableView


class DataTable(QWidget):
    """Display rows using a simple column and data configuration."""

    row_clicked = Signal(object, object)
    row_double_clicked = Signal(object, object)
    selection_changed = Signal(object, object)
    selection_ids_changed = Signal(object)
    cell_clicked = Signal(object, str)
    cell_double_clicked = Signal(object, str)
    action_triggered = Signal(object, str)
    data_edited = Signal(object, str, object, object)
    load_completed = Signal(int)
    load_progress = Signal(int)
    load_conflict = Signal(object)
    changes_changed = Signal(int)
    search_finished = Signal(str, int)
    _loading_changed = Signal()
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
        search_columns: Sequence[str] | None = None,
        search_cache_bytes: int = 32 * 1024**2,
        sortable: bool = True,
        filterable: bool = True,
        ribbon: Sequence[RibbonItem] | None = None,
        selectable: bool = True,
        selection_mode: Literal["single", "multiple", "cells"] = "single",
        editable: bool = False,
        row_style: Rule | None = None,
        theme: ThemeName | ThemeConfig = "auto",
        locale_name: str | None = None,
        show_row_numbers: bool = False,
        alternating_rows: bool = False,
        row_height: int | None = None,
        accessible_name: str = "Data table",
        show_row_count: bool = False,
        show_changes: bool = False,
        loading_overlay: bool = False,
        column_menu: bool = True,
        movable_columns: bool = False,
        stretch_columns: bool = False,
        collapse_filters_at: int | None = None,
    ) -> None:
        app = QApplication.instance()
        if app is not None and QThread.currentThread() != app.thread():
            raise RuntimeError("DataTable must be created on the GUI thread")
        super().__init__(parent)
        self._last_fetch: FetchRows | None = None
        self._active_pages: PageController | None = None
        self._preferences: Preferences | None = None
        self._loads = LoadState()
        self._load_signals = LoadSignals()
        self._load_signals.batch.connect(self._receive_batch, Qt.ConnectionType.QueuedConnection)
        self._load_signals.completed.connect(self._finish_load, Qt.ConnectionType.QueuedConnection)
        self.destroyed.connect(self._loads.close, Qt.ConnectionType.DirectConnection)
        self._columns = normalize_columns(columns)
        if locale_name:
            self._columns = tuple(
                replace(c, locale_name=locale_name) if not c.locale_name else c
                for c in self._columns
            )
        self._column_indexes = {column.key: index for index, column in enumerate(self._columns)}
        if row_height is not None and (type(row_height) is not int or row_height < 1):
            raise ValueError("row_height must be a positive integer")
        if selection_mode not in ("single", "multiple", "cells"):
            raise ValueError("selection_mode must be 'single', 'multiple' or 'cells'")
        for name, flag in (
            ("searchable", searchable),
            ("sortable", sortable),
            ("filterable", filterable),
            ("selectable", selectable),
            ("editable", editable),
            ("show_row_numbers", show_row_numbers),
            ("alternating_rows", alternating_rows),
            ("show_row_count", show_row_count),
            ("show_changes", show_changes),
            ("loading_overlay", loading_overlay),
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
        self._model.value_edited.connect(self.data_edited)
        self._model.value_changed.connect(self.data_changed)
        self._model.edit_rejected.connect(self._on_edit_rejected)
        self._proxy = DataTableProxyModel(
            self._model, self, search_columns=search_columns, search_cache_bytes=search_cache_bytes
        )
        self._load_signals.searched.connect(self._finish_search, Qt.ConnectionType.QueuedConnection)
        self._view = TableView(self._columns, self)
        self._column_delegates: dict[int, QAbstractItemDelegate] = {}
        self._view.setAccessibleName(accessible_name)
        self._view.setModel(self._proxy)
        self._view.setWordWrap(False)
        self._view.setTextElideMode(Qt.TextElideMode.ElideRight)
        self._view.setAlternatingRowColors(alternating_rows)
        self._view.setHorizontalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._view.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self._cell_mode = selectable and selection_mode == "cells"
        self._view.setSelectionBehavior(
            QAbstractItemView.SelectionBehavior.SelectItems
            if self._cell_mode
            else QAbstractItemView.SelectionBehavior.SelectRows
        )
        selection_modes = QAbstractItemView.SelectionMode
        self._view.setSelectionMode(
            {
                "single": selection_modes.SingleSelection,
                "multiple": selection_modes.ExtendedSelection,
                "cells": selection_modes.ContiguousSelection,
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
        self._view.action_key.connect(self._on_click)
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
        layout.setSpacing(0)
        self._controls = Controls(self, layout, collapse_filters_at)
        self._search_input = self._controls.search
        self._filter_input = self._controls.value
        self._filter_panel = self._controls.panel
        self._filter_toggle = self._controls.filters
        self._find = self._controls.find
        self._columns_button = self._controls.columns
        self._search_input.textChanged.connect(self._queue_search)
        self._search_input.returnPressed.connect(self._apply_search)
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(150)
        self._search_timer.timeout.connect(self._apply_search)
        self._snapshot_timer = QTimer(self)
        self._snapshot_timer.timeout.connect(self._send_search_batch)
        defaults: list[RibbonItem] = []
        if searchable:
            defaults.append("search")
        if filterable and self._controls.column.count():
            defaults.append("filters")
        defaults.append("columns")
        self.set_ribbon(defaults if ribbon is None else ribbon)
        self._toolbar = QWidget(self)
        self._toolbar_layout = QHBoxLayout(self._toolbar)
        self._toolbar_layout.addStretch()
        self._toolbar.hide()
        layout.addWidget(self._toolbar)
        self._row_actions: dict[str, Callable[[list[RowId]], None]] = {}
        self._frozen: FrozenView | None = None
        self._groups: GroupPanel | None = None
        layout.addWidget(self._view, 1)
        self._overlay = LoadingOverlay(self) if loading_overlay else None
        self._replace_dialog: cells.ReplaceDialog | None = None
        self._actions: dict[str, QAction] = {}
        for name, sequence, callback in (
            ("paste", QKeySequence.StandardKey.Paste, self._try_paste),
            ("undo", QKeySequence.StandardKey.Undo, self.undo),
            ("redo", QKeySequence.StandardKey.Redo, self.redo),
            ("replace", QKeySequence.StandardKey.Replace, self.show_find_replace),
        ):
            shortcut = QAction(self._view)
            shortcut.setShortcut(QKeySequence(sequence))
            shortcut.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            shortcut.triggered.connect(lambda checked=False, fn=callback: fn())
            self._view.addAction(shortcut)
            self._actions[name] = shortcut
        if self._cell_mode:
            self._add_action("copy_cells", "Copy cells", "Ctrl+C", self.copy_selected_cells)
            self._add_action("clear_cells", "Clear cells", "Delete", self._try_clear)

        self._status_state: Literal["ready", "loading", "error"] = "ready"
        self._status_message: str | None = None
        self._show_row_count = show_row_count
        self._show_changes = show_changes
        self._total_key: str | None = None
        self._total_scope: Literal["all", "matching", "selected"] = "matching"
        self._add_status_bar(layout)
        self._model.pending_count_changed.connect(self.changes_changed)
        self._model.pending_count_changed.connect(self._schedule_status)
        if column_menu:
            self._install_column_actions(sortable)
        self._theme: ThemeManager = ThemeManager(self, self._view, theme, row_height)
        self._controls.icons()
        delegate = DataTableDelegate(self._model, self._proxy, self._theme, self._view)
        delegate.row_style = row_style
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
        self._status_bar.setObjectName("footer")
        status_layout.setContentsMargins(10, 6, 10, 6)
        self._status_label = QLabel(self._status_bar)
        self._status_label.setTextFormat(Qt.TextFormat.PlainText)
        self._status_label.setWordWrap(True)
        status_layout.addWidget(self._status_label)
        self._selection_label = QLabel(self._status_bar)
        self._selection_label.setObjectName("selectedCount")
        status_layout.addWidget(self._selection_label)
        self._pending_label = QLabel(self._status_bar)
        status_layout.addWidget(self._pending_label)
        status_layout.addStretch()
        self._summary = QLabel(self._status_bar)
        self._summary.setTextFormat(Qt.TextFormat.PlainText)
        status_layout.addWidget(self._summary)
        self._remove_one = QPushButton(self._status_bar)
        self._remove_one.clicked.connect(self.clear_filters)
        status_layout.addWidget(self._remove_one)
        self._cancel = QPushButton(self.tr("Cancel"), self._status_bar)
        self._cancel.clicked.connect(self.cancel_load)
        status_layout.addWidget(self._cancel)
        self._clear_matching = QPushButton(self.tr("Clear search and filters"), self._status_bar)
        self._clear_matching.clicked.connect(self.clear_search_and_filters)
        status_layout.addWidget(self._clear_matching)
        layout.addWidget(self._status_bar)
        self._status_timer = QTimer(self)
        self._status_timer.setSingleShot(True)
        self._status_timer.timeout.connect(self._refresh_status)
        for signal in (
            self._proxy.dataChanged,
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
            message = self._status_message or self.tr("Loading records…")
        elif self._status_state == "error":
            message = self._status_message or self.tr("Unable to load records")
        elif no_matches:
            message = self.tr("No matching rows")
        elif total == 0:
            message = self.tr("No records")
        elif self._show_row_count:
            message = self.tr("{matching:,} of {total:,} rows").format(
                matching=matching, total=total
            )
        if self._overlay:
            self._overlay.label.setText(message)
            self._overlay.cancel.setVisible(self._loads.request is not None)
            self._overlay.setVisible(self._status_state == "loading")
            self._overlay.position()
        self._cancel.setVisible(self._loads.request is not None and self._overlay is None)
        self._status_label.setText(message)
        self._status_label.setProperty("error", self._status_state == "error")
        self._status_label.style().unpolish(self._status_label)
        self._status_label.style().polish(self._status_label)
        self._selection_label.setText(
            self.tr("{count:,} selected").format(count=len(self._selected_ids))
            if self._selected_ids and self._show_row_count
            else ""
        )
        single = no_matches and bool(self._proxy.query_text) and len(self._proxy.filters) == 1
        if single:
            f = self._proxy.filters[0]
            title = self._proxy.columns[f.key].title if isinstance(f, Filter) else ""
            self._remove_one.setText(f"Clear {title or 'active'} filter")
        self._remove_one.setVisible(single)
        self._clear_matching.setVisible(no_matches)
        if self._total_key:
            column = self._proxy.columns[self._total_key]
            value = self.aggregate(column.key, "sum", scope=self._total_scope)
            self._summary.setText(
                f"{self._total_scope.title()} · {column.title}   {format_value(value, column)}"
            )
        else:
            self._summary.clear()
        pending = self.pending_count() if self._show_changes else 0
        self._pending_label.setText(self.tr("{count:,} unsaved").format(count=pending))
        self._pending_label.setVisible(bool(pending))
        self._status_bar.setVisible(bool(message or self._total_key or pending))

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
        self._loading_changed.emit()

    def clear_search_and_filters(self) -> None:
        """Clear the search (including pending input) and all filters in one pass."""
        self._model.check_thread()
        self.cancel_search()
        self._search_timer.stop()
        if self._search_input is not None:
            with QSignalBlocker(self._search_input):
                self._search_input.clear()
        self._controls.sync_hint()
        self._proxy.clear_query_and_filters()
        self._refresh_filter_controls()
        self._refresh_status()

    def _install_column_actions(self, sortable: bool) -> None:
        self._interactive_sort = sortable
        header = self._view.horizontalHeader()
        header.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        header.customContextMenuRequested.connect(self._open_header_menu)
        self._add_action("menu", "Table actions", "Alt+Down", self._open_keyboard_menu)
        self._add_action("copy_rows", "Copy selected rows", "Ctrl+Shift+C", self.copy_selected_rows)

    def _add_action(self, name: str, label: str, key: str, callback: Callable[[], object]) -> None:
        action = QAction(label, self._view)
        action.setShortcut(QKeySequence(key))
        action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
        action.triggered.connect(lambda checked=False: callback())
        self._view.addAction(action)
        self._actions[name] = action

    def set_shortcut(self, action: str, key: str | QKeySequence | None) -> None:
        """Bind a table action to a Qt key sequence. None removes its binding."""
        self._model.check_thread()
        sequence = QKeySequence(key) if key is not None else QKeySequence()
        if key is not None and not sequence.toString():
            raise ValueError("Invalid keyboard shortcut")
        if action == "find":
            self._find.setKey(sequence)
            hint = sequence.toString(QKeySequence.SequenceFormat.NativeText)
            self._controls.hint.setText(hint)
            self._controls.search.setToolTip(hint)
        else:
            self._actions[action].setShortcut(sequence)

    def show_find_replace(self) -> None:
        """Open a modeless search and replace dialog for editable text."""
        self._model.check_thread()
        if self._replace_dialog is None:
            self._replace_dialog = cells.ReplaceDialog(self)
        self._replace_dialog.show()
        self._replace_dialog.activateWindow()
        self._replace_dialog.query.setFocus()
        self._replace_dialog.query.selectAll()

    def find_next(
        self, text: str, *, column_key: str | None = None, case_sensitive: bool = False
    ) -> bool:
        """Select the next editable text match in display order, wrapping once."""
        return bool(
            cells.replace_text(
                self,
                text,
                None,
                all_matches=False,
                case_sensitive=case_sensitive,
                column_key=column_key,
            )
        )

    def replace_text(
        self,
        text: str,
        replacement: str,
        *,
        all_matches: bool = False,
        column_key: str | None = None,
        case_sensitive: bool = False,
    ) -> int:
        """Replace one or all literal matches in visible editable text in one undo step."""
        if not isinstance(replacement, str):
            raise TypeError("replacement must be a string")
        return cells.replace_text(
            self,
            text,
            replacement,
            all_matches=all_matches,
            case_sensitive=case_sensitive,
            column_key=column_key,
        )

    def select_cells(self, start_id: RowId, start_key: str, end_id: RowId, end_key: str) -> None:
        """Select a rectangle by opposite corners in displayed order, skipping hidden fields."""
        cells.select_rectangle(self, start_id, start_key, end_id, end_key)

    def get_selected_cells(self) -> list[tuple[RowId, str]]:
        """List selected visible (row ID, column key) pairs in display order."""
        return cells.selected_cells(self)

    def copy_selected_cells(self, *, formatted: bool = True) -> None:
        """Copy selected visible cells as tab-separated values."""
        cells.copy_cells(self, formatted)

    def clear_selected_cells(self) -> None:
        """Set selected visible cells to None as one validated, undoable edit."""
        changes: dict[RowId, RowData] = {}
        for ident, key in self.get_selected_cells():
            changes.setdefault(ident, {})[key] = None
        self._model.edit_rows(changes)

    def _try_clear(self) -> None:
        try:
            self.clear_selected_cells()
            self._show_edit_feedback("")
        except (ValueError, TypeError, ArithmeticError) as error:
            self._show_edit_feedback(str(error))

    def _open_header_menu(self, point: QPoint) -> None:
        header = self._view.horizontalHeader()
        self._open_column_menu(header.logicalIndexAt(point), header.viewport().mapToGlobal(point))

    def _open_keyboard_menu(self) -> None:
        current = self._view.currentIndex()
        point = self._view.visualRect(current).bottomLeft() if current.isValid() else QPoint()
        self._open_column_menu(current.column(), self._view.viewport().mapToGlobal(point))

    def _open_column_menu(self, index: int, position: QPoint) -> None:
        open_column_menu(self, index, position)

    def _populate_columns(self, visibility: QMenu, *, reset: bool = True) -> None:
        populate_columns(self, visibility, reset=reset)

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

    @property
    def ribbon(self) -> tuple[RibbonItem, ...]:
        """Return controls in configured order, including overflow items."""
        return self._controls.order

    def set_ribbon(self, items: Sequence[RibbonItem]) -> None:
        """Show an ordered subset of search, filters and columns without losing state."""
        self._model.check_thread()
        self._controls.set_order(items)

    def add_ribbon_item(self, item: RibbonItem) -> None:
        """Append an absent ribbon control."""
        self._model.check_thread()
        if item not in self.ribbon:
            self.set_ribbon((*self.ribbon, item))

    def remove_ribbon_item(self, item: RibbonItem) -> None:
        """Hide a control, retaining its values and applied predicates."""
        self._model.check_thread()
        if item not in DEFAULT_RIBBON:
            raise ValueError(f"Unknown ribbon item: {item!r}")
        self.set_ribbon([key for key in self.ribbon if key != item])

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        if hasattr(self, "_controls"):
            self._controls.arrange()

    def _refresh_filter_controls(self) -> None:
        self._controls.refresh()
        self._schedule_status()

    def _queue_search(self, text: str) -> None:
        self.cancel_search()
        if text:
            self._search_timer.start()
        else:
            self.clear_search()

    def _apply_search(self) -> None:
        if self._search_input is not None:
            text = self._search_input.text()
            if text and self.row_count() >= 10_000:
                self.search_async(text)
            else:
                self.search(text)

    def set_data(self, data: Iterable[RowInput]) -> None:
        """Supersede any pending load and replace the dataset after validating every row."""
        self._model.check_thread()
        had_load = self._loads.invalidate()
        revision = self._loads.revision
        if had_load:
            self.set_status()
        self._model.replace_rows(data)
        if self._loads.revision == revision and not isinstance(data, PreparedRows):
            self._set_page_controller(None)
        if had_load and self._loads.revision == revision:
            self._refresh_status()

    @classmethod
    def from_query(
        cls,
        connection_factory: Factory,
        sql: str,
        params: Params = (),
        *,
        exclude: Sequence[str] = (),
        overrides: Mapping[str, ColumnDefinition] | None = None,
        converters: Converters | None = None,
        **options: Any,
    ) -> "DataTable":
        """Fetch synchronously on a dedicated thread to discover columns before construction.

        Only homogeneous native types are inferred. Excluded fields remain row metadata.
        For non-blocking startup, configure columns and call load_sql instead.
        """
        from concurrent.futures import ThreadPoolExecutor

        query = Query(connection_factory, sql, deepcopy(params), dict(converters or {}))
        names: list[str] = []
        with ThreadPoolExecutor(max_workers=1) as pool:
            rows = pool.submit(list, query.rows(names)).result()
        columns = infer_columns(names, rows, exclude, overrides or {})
        table = cls(columns=columns, data=rows, **options)
        table._last_fetch = query.rows
        return table

    def load_sql(
        self,
        connection_factory: Factory,
        sql: str,
        params: Params = (),
        *,
        converters: Converters | None = None,
        conflict_policy: ConflictPolicy = "report",
        **options: Any,
    ) -> Thread:
        """Execute bound SQL using worker-owned resources. Extra options go to load_async."""
        self._model.check_thread()
        query = Query(connection_factory, sql, deepcopy(params), dict(converters or {}))
        return self._load_source(query.rows, conflict_policy, options)

    def load_api(
        self,
        url: str,
        *,
        rows_path: str | Sequence[str] | None = None,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
        map_row: MapRow | None = None,
        timeout: float = 10.0,
        conflict_policy: ConflictPolicy = "report",
        **options: Any,
    ) -> Thread:
        """GET JSON records on a worker and load them into the table.

        Pass rows_path for a nested array, such as "data.items". map_row converts
        each object on the worker. Extra options go to load_async. Use refresh
        to repeat the request, or cancel_load to discard a pending result.
        """
        self._model.check_thread()
        source = JsonApiSource(
            url,
            rows_path=rows_path,
            params=params,
            headers=headers,
            map_row=map_row,
            timeout=timeout,
        )
        return self._load_source(source.fetch_rows, conflict_policy, options)

    def load_paged_api(
        self,
        url: str,
        *,
        rows_path: str | Sequence[str] | None = None,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
        map_row: Callable[[RowData], RowData] | None = None,
        timeout: float = 10.0,
        pagination: ApiPagination | None = None,
        page_size: int = 25,
        cache_pages: int = 3,
        show_pagination: bool = True,
        page_sizes: Sequence[int] | None = (25, 50, 100),
        show_navigation: bool = True,
        show_count: bool = True,
        show_refresh: bool = True,
        on_error: LoadError | None = None,
    ) -> PageController:
        """Load the first JSON page and return a controller for on-demand navigation.

        The table needs a stable row_key. Common row and count fields are
        discovered automatically. ApiPagination configures the endpoint's
        paging contract. Hide or customise the controls independently.
        """
        self._model.check_thread()
        if self.has_changes():
            raise LoadConflictError("Accept or revert pending changes before paging")
        source = JsonApiPageSource(
            url,
            pagination=pagination,
            rows_path=rows_path,
            params=params,
            headers=headers,
            map_row=map_row,
            timeout=timeout,
        )
        controller = PageController(
            self, source, page_size=page_size, cache_pages=cache_pages, on_error=on_error
        )
        if show_pagination:
            controller.show_pagination(
                None if pagination is not None and pagination.size_param is None else page_sizes,
                show_navigation=show_navigation,
                show_count=show_count,
                show_refresh=show_refresh,
            )
        controller.go_to(0)
        return controller

    def refresh(self, *, conflict_policy: ConflictPolicy = "report", **options: Any) -> Thread:
        """Repeat the last SQL or API request. Replacement can discard unsaved changes."""
        self._model.check_thread()
        if self._active_pages is not None:
            if conflict_policy != "report":
                raise ValueError("Paged refresh requires resolving pending changes first")
            return self._active_pages.load(self._active_pages.request, refresh=True, **options)
        if self._last_fetch is None:
            raise ValueError("No previous query")
        return self._run_source(self._last_fetch, conflict_policy, options)

    def _load_source(
        self, fetch: FetchRows, policy: ConflictPolicy, options: dict[str, Any]
    ) -> Thread:
        worker = self._run_source(fetch, policy, options)
        self._last_fetch = fetch
        return worker

    def _run_source(
        self, fetch: FetchRows, policy: ConflictPolicy, options: dict[str, Any]
    ) -> Thread:
        if policy != "replace" and self.has_changes():
            raise LoadConflictError("Accept or revert pending changes before refreshing")
        return self.load_async(fetch, conflict_policy=policy, **options)

    def _set_page_controller(self, controller: PageController | None) -> None:
        if self._active_pages is not None and self._active_pages is not controller:
            self._active_pages.hide_pagination()
        self._active_pages = controller

    def load_async(
        self,
        fetch_rows: FetchRows,
        *,
        on_success: LoadSuccess | None = None,
        on_error: LoadError | None = None,
        clear_on_error: bool = False,
        conflict_policy: ConflictPolicy = "keep",
        on_complete: Callable[[int], None] | None = None,
        on_progress: Callable[[int], None] | None = None,
        incremental: bool = False,
        batch_size: int = 1000,
        buffer_size: int = 2,
        _cancel: Event | None = None,
        _page_controller: PageController | None = None,
    ) -> Thread:
        """Fetch rows on a daemon thread and apply them via set_data on the GUI thread.

        Atomic replacement is the default. Incremental mode retains applied
        batches on cancellation. Progress and completion callbacks receive counts.
        New local changes discard results unless conflict_policy is "replace".
        Use "report" to deliver LoadConflictError to on_error.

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

        if conflict_policy not in ("keep", "report", "replace"):
            raise ValueError("Invalid conflict_policy")
        if type(incremental) is not bool:
            raise TypeError("incremental must be a bool")
        if any(type(n) is not int or n < 1 for n in (batch_size, buffer_size)):
            raise ValueError("batch_size and buffer_size must be positive integers")
        if any(f is not None and not callable(f) for f in (on_progress, on_complete)):
            raise TypeError("Progress and completion handlers must be callable")
        self._loads.invalidate()
        self._set_page_controller(_page_controller)
        request = LoadRequest(
            on_success,
            on_error,
            clear_on_error,
            self._model.revision,
            conflict_policy,
            on_complete,
            on_progress,
        )
        if _cancel is not None:
            request.cancelled = _cancel
        self._loads.request = request
        self.set_status("loading")
        worker = Thread(
            target=run_load,
            args=(
                fetch_rows,
                request.cancelled,
                self._load_signals,
                self._model.schema,
                self._model.next_id,
                batch_size if incremental else None,
                buffer_size,
            ),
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
    def _receive_batch(self, cancelled: Event, batch: Batch) -> None:
        receive_batch(self, cancelled, batch)

    @Slot(object, object)
    def _finish_load(self, cancelled: Event, result: LoadResult) -> None:
        finish_load(self, cancelled, result)

    def sync_rows(self, rows: Iterable[RowInput], *, remove_missing: bool = False) -> None:
        """Reconcile complete records by row_key, retaining surviving selection and scroll."""
        self._model.check_thread()
        selected = [] if self._cell_mode else self.get_selected_ids()
        bars = (self._view.horizontalScrollBar(), self._view.verticalScrollBar())
        offsets = [bar.value() for bar in bars]
        self._model.sync(rows, remove_missing)
        # Qt preserves selected cells through incremental changes. Reselecting
        # their rows would silently widen a rectangle to every visible field.
        if not self._cell_mode:
            self.select_rows(k for k in selected if self.has_row(k))
        for bar, value in zip(bars, offsets, strict=True):
            bar.setValue(value)
        self._view.viewport().update()

    def has_changes(self) -> bool:
        """Return whether current records differ from the accepted baseline."""
        self._model.check_thread()
        return self._model.dirty()

    def pending_count(self) -> int:
        """Count distinct unsaved rows, including insertions and deletions."""
        self._model.check_thread()
        return self._model.pending_count()

    def get_changes(self) -> Changes:
        """Return independent inserted, updated, deleted, original and changed-field maps."""
        self._model.check_thread()
        return self._model.changes()

    def get_inserted_rows(self) -> list[RowData]:
        """Return pending additions in source order."""
        return list(self.get_changes()["inserted"].values())

    def get_updated_rows(self) -> list[RowData]:
        """Return pending modifications in source order."""
        return list(self.get_changes()["updated"].values())

    def get_deleted_rows(self) -> list[RowData]:
        """Return deleted records as originally loaded."""
        return list(self.get_changes()["deleted"].values())

    def accept_changes(self) -> None:
        """Establish the current records as the saved baseline and clear history."""
        self._model.accept()
        self._show_edit_feedback("")
        self._view.viewport().update()

    def revert_changes(self) -> None:
        """Restore accepted records and IDs, including deleted records, in original order."""
        self._model.revert()
        self._view.viewport().update()
        self._show_edit_feedback("")

    def set_row_error(self, row_id: RowId, message: str | None) -> None:
        """Mark a row with a validation or save error. None clears the error."""
        self._model.check_thread()
        self._model.position(row_id)
        if message:
            self._model.errors[deepcopy(row_id)] = message
        else:
            self._model.errors.pop(row_id, None)
        self._show_edit_feedback(message or "")
        self._view.viewport().update()

    def undo(self) -> bool:
        """Undo a single edit or one grouped update, if available."""
        return self._model.history(redo=False)

    def redo(self) -> bool:
        """Reapply the last undone update, if available."""
        return self._model.history(redo=True)

    def paste(self, text: str | None = None) -> None:
        """Paste a TSV rectangle at the current visible cell as one validated edit."""
        self._model.check_thread()
        current = self._view.currentIndex()
        if not current.isValid():
            raise ValueError("Select a starting cell")
        matrix = list(
            csv.reader(
                StringIO(QApplication.clipboard().text() if text is None else text),
                dialect="excel-tab",
                strict=True,
            )
        )
        keys = self.get_column_keys(visible=True)
        start = keys.index(self._columns[current.column()].key)
        if (
            not matrix
            or not matrix[0]
            or any(len(r) != len(matrix[0]) for r in matrix)
            or start + len(matrix[0]) > len(keys)
            or current.row() + len(matrix) > self.row_count(True)
        ):
            raise ValueError("Paste a rectangle within the visible table")
        changes = {
            self._model.id_at(self._proxy.record_row(i)): dict(
                zip(keys[start : start + len(values)], values, strict=True)
            )
            for i, values in enumerate(matrix, current.row())
        }
        self._model.edit_rows(changes)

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
        if (
            self._cell_mode
            or self._view.selectionMode() == QAbstractItemView.SelectionMode.ExtendedSelection
        ):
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
        return selected_source_rows(self)

    def _on_selection_change(self) -> None:
        selection_changed(self)

    def _on_click(self, index: QModelIndex) -> None:
        if index.isValid():
            row = self._proxy.record_index(index).row()
            ident = self._model.id_at(row)
            column = self._columns[index.column()]
            snapshot = self._model.snapshot(row)
            self.cell_clicked.emit(ident, column.key)
            if column.presentation in ("button", "icon", "link"):
                self.action_triggered.emit(ident, column.key)
            elif (
                column.presentation == "checkbox"
                and self._model.editable_columns[index.column()]
                and self.has_row(ident)
            ):
                self._model.setData(
                    self._model.index(self._model.position(ident), index.column()),
                    not snapshot.get(column.key),
                )
            self.row_clicked.emit(ident, snapshot)

    def _on_double_click(self, index: QModelIndex) -> None:
        if index.isValid():
            row = self._proxy.record_index(index).row()
            ident = self._model.id_at(row)
            snapshot = self._model.snapshot(row)
            self.cell_double_clicked.emit(ident, self._columns[index.column()].key)
            self.row_double_clicked.emit(ident, snapshot)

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
        self.cancel_search()
        self._search_timer.stop()
        if self._search_input is not None:
            with QSignalBlocker(self._search_input):
                self._search_input.setText(text)
        self._controls.sync_hint()
        self._proxy.set_query(text)

    def search_async(self, text: str) -> Thread:
        """Match bounded snapshots off-thread. Keep the Qt event loop running until delivery."""
        self._model.check_thread()
        if not isinstance(text, str):
            raise TypeError("search text must be a string")
        self.cancel_search()
        self._search_timer.stop()
        cancel = self._loads.search = Event()
        revision = self._model.revision
        self._snapshot_revision = revision
        self._snapshot_position = 0
        count = self.row_count() if text else 0
        self._snapshot_count = count
        batches: Queue[tuple[tuple[RowId, tuple[str, ...]], ...]] = Queue(maxsize=2)
        self._search_batches = batches
        relay = self._load_signals

        def match() -> None:
            query = text.casefold()
            matches = set()
            processed = 0
            while processed < count and not cancel.is_set():
                try:
                    batch = batches.get(timeout=0.05)
                except Empty:
                    continue
                for ident, texts in batch:
                    if any(query in cell.casefold() for cell in texts):
                        matches.add(ident)
                processed += len(batch)
            if not cancel.is_set():
                relay.searched.emit(cancel, (revision, text, matches))

        worker = Thread(target=match, name="QtDataTable search", daemon=True)
        worker.start()
        if count:
            self._snapshot_timer.start(1)
            self._send_search_batch()
        return worker

    def _send_search_batch(self) -> None:
        if self._model.revision != self._snapshot_revision:
            self.cancel_search()
            return
        if self._search_batches.full():
            return
        start = self._snapshot_position
        stop = min(self._snapshot_count, start + 256)
        try:
            batch = self._proxy.search_snapshot(range(start, stop))
        except Exception as error:
            self.cancel_search()
            self.set_status("error", message=str(error))
            return
        self._search_batches.put_nowait(batch)
        self._snapshot_position = stop
        if stop == self._snapshot_count:
            self._snapshot_timer.stop()

    def cancel_search(self) -> None:
        """Cancel a pending worker search without changing the applied query."""
        self._model.check_thread()
        self._loads.search.set()
        self._snapshot_timer.stop()

    @Slot(object, object)
    def _finish_search(self, cancel: Event, result: tuple[int, str, set[RowId]]) -> None:
        revision, text, matches = result
        if (
            cancel is self._loads.search
            and not cancel.is_set()
            and revision == self._model.revision
        ):
            if self._search_input is not None:
                with QSignalBlocker(self._search_input):
                    self._search_input.setText(text)
            self._controls.sync_hint()
            self._proxy.set_query(text, matches if text else None)
            self.search_finished.emit(text, self.row_count(True))

    def set_filters(self, filters: Sequence[Expression] | Expression) -> None:
        """Validate all top-level predicates and apply their conjunction in one pass."""
        self._model.check_thread()
        self._proxy.set_filters(
            [filters] if isinstance(filters, (Filter, FilterGroup)) else filters
        )
        self._refresh_filter_controls()

    def _sort_indexes(
        self, keys: Sequence[tuple[str, bool]]
    ) -> tuple[tuple[int, Qt.SortOrder], ...]:
        result = []
        seen = set()
        for key, ascending in keys:
            index = self._column_indexes[key]
            if type(ascending) is not bool or key in seen or not self._columns[index].sortable:
                raise ValueError(f"Invalid or duplicate sort key {key}")
            seen.add(key)
            result.append(
                (index, Qt.SortOrder.AscendingOrder if ascending else Qt.SortOrder.DescendingOrder)
            )
        return tuple(result)

    def set_sort(self, keys: Sequence[tuple[str, bool]]) -> None:
        """Apply stable (column, ascending) keys from highest to lowest priority."""
        self._model.check_thread()
        orders = self._sort_indexes(keys)
        self._proxy.set_orders(orders)
        header = self._view.horizontalHeader()
        header.setSortIndicator(self._proxy.sortColumn(), self._proxy.sortOrder())
        header.setSortIndicatorShown(bool(orders))
        header.viewport().update()

    def bind_settings(self, settings: QSettings, key: str) -> bool:
        """Restore this view, then save changes automatically. Return whether a view existed."""
        self._model.check_thread()
        if not isinstance(settings, QSettings) or not isinstance(key, str) or not key.strip():
            raise ValueError("Supply QSettings and a non-blank key")
        if self._preferences is not None:
            raise ValueError("Settings already bound")
        saved = settings.value(key)
        if saved is not None:
            state = json.loads(saved)
            if not isinstance(state, dict):
                raise ValueError("Expected a saved view")
            self.restore_view_state(state)
        self._preferences = Preferences(self, settings, key)
        return saved is not None

    def save_settings(self) -> None:
        """Flush a bound view to QSettings immediately."""
        self._model.check_thread()
        if self._preferences is None:
            raise ValueError("Call bind_settings first")
        self._preferences.save()
        self._preferences.settings.sync()

    def get_view_state(self) -> dict[str, Any]:
        """Return versioned layout, search, filters and sort settings."""
        self._model.check_thread()
        return {
            "version": 1,
            "layout": self.get_column_layout(),
            "search": self._proxy.query_text,
            "filters": encode(self._proxy.filters),
            "sort": [
                [self._columns[i].key, d == Qt.SortOrder.AscendingOrder]
                for i, d in self._proxy._ordering.sorts
            ],
        }

    def restore_view_state(self, state: Mapping[str, Any]) -> None:
        """Validate and restore a saved view."""
        self._model.check_thread()
        if (
            type(state.get("version")) is not int
            or state["version"] != 1
            or not isinstance(state.get("search"), str)
        ):
            raise ValueError("Invalid view state")
        filters = decode(state["filters"])
        for f in filters:
            compile_filter(f, self._proxy.columns)
        self._sort_indexes(state["sort"])
        self.restore_column_layout(state["layout"])
        self.set_sort(state["sort"])
        self.set_filters(filters)
        self.search(state["search"])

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
        self._refresh_filter_controls()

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

    def _try_paste(self) -> None:
        try:
            self.paste()
        except (ValueError, TypeError, ArithmeticError, csv.Error) as error:
            self._show_edit_feedback(str(error))

    def freeze_columns(self, count: int) -> None:
        """Pin the first count visible columns during horizontal scrolling. Zero unpins."""
        self._model.check_thread()
        if type(count) is not int or not 0 <= count <= len(self._columns):
            raise ValueError("Invalid frozen column count")
        if self._frozen is None:
            self._frozen = FrozenView(self)
        self._frozen.count = count
        self._frozen.sync()

    def group_by(self, key: str | None, *, subtotal: str | None = None) -> None:
        """Show expandable matching groups with record details. Pass None to hide."""
        self._model.check_thread()
        for name in (key, subtotal):
            if name is not None and name not in self._column_indexes:
                raise KeyError(name)
        if self._groups is None:
            self._groups = GroupPanel(self)
            layout = self.layout()
            assert isinstance(layout, QVBoxLayout)
            layout.insertWidget(layout.indexOf(self._view), self._groups)
        self._groups.key = key
        self._groups.subtotal = subtotal
        self._groups.refresh()

    def add_toolbar_action(self, label: str, callback: Callable[[list[RowId]], None]) -> None:
        """Add a host action receiving selected IDs in display order."""
        self._model.check_thread()
        button = QPushButton(label, self._toolbar)
        button.clicked.connect(lambda: callback(self.get_selected_ids()))
        self._toolbar_layout.insertWidget(self._toolbar_layout.count() - 1, button)
        self._toolbar.show()

    def add_row_action(self, label: str, callback: Callable[[list[RowId]], None]) -> None:
        """Add a row context action using current selection, selecting the target if needed."""
        self._model.check_thread()
        if not self._row_actions:
            self._view.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            self._view.customContextMenuRequested.connect(self._row_menu)
        self._row_actions[label] = callback

    def _row_menu(self, point: QPoint) -> None:
        index = self._view.indexAt(point)
        if not index.isValid():
            return
        if not self._view.selectionModel().isSelected(index):
            self.select_rows([self._model.id_at(self._proxy.record_row_at(index))])
        menu = QMenu(self)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for label, callback in self._row_actions.items():
            menu.addAction(label).triggered.connect(
                lambda checked=False, fn=callback: fn(self.get_selected_ids())
            )
        menu.popup(self._view.viewport().mapToGlobal(point))

    def aggregate(
        self,
        column_key: str,
        operation: Literal["sum", "average", "count"] = "sum",
        *,
        scope: Literal["all", "matching", "selected"] = "matching",
    ) -> Decimal | int | None:
        """Count non-null values or sum/average finite numbers in the requested scope."""
        self._model.check_thread()
        if scope not in ("all", "matching", "selected") or operation not in (
            "sum",
            "average",
            "count",
        ):
            raise ValueError("Unknown aggregate operation or scope")
        column = self._proxy.columns[column_key]
        rows = (
            self._selected_source_rows()
            if scope == "selected"
            else self._source_rows("all" if scope == "all" else "visible")
        )
        values = (self._model.value_at(i, column.key) for i in rows)
        if operation == "count":
            return sum(value is not None for value in values)
        total = Decimal(0)
        count = 0
        for value in values:
            if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool):
                n = Decimal(str(value))
                if n.is_finite():
                    total += n
                    count += 1
        if operation == "sum":
            return total
        return total / count if count else None

    def show_total(
        self, column_key: str | None, *, scope: Literal["all", "matching", "selected"] = "matching"
    ) -> None:
        """Display a labelled footer sum or remove it with None."""
        self._model.check_thread()
        if scope not in ("all", "matching", "selected"):
            raise ValueError("Unknown scope")
        if column_key is not None and column_key not in self._column_indexes:
            raise KeyError(column_key)
        self._total_key = column_key
        self._total_scope = scope
        self._refresh_status()

    def auto_fit(self, *, sample_size: int = 100, maximum: int = 500) -> None:
        """Size visible columns from a bounded sample of matching records."""
        self._model.check_thread()
        if any(type(n) is not int or n < 1 for n in (sample_size, maximum)):
            raise ValueError("Use positive integer size limits")
        metrics = self._view.fontMetrics()
        for key in self.get_column_keys(visible=True):
            column = self._proxy.columns[key]
            width = metrics.horizontalAdvance(column.title or "") + 42
            for row in range(min(sample_size, self.row_count(True))):
                label = self._proxy.index(row, self._column_indexes[key]).data()
                width = max(width, metrics.horizontalAdvance(label) + 36)
            self.set_column_width(key, max(column.min_width, min(maximum, width)))

    def print_table(self, printer: Any, *, scope: Literal["all", "visible"] = "visible") -> None:
        """Print formatted visible columns to a configured QPrinter with repeating headers."""
        from .printing import print_table

        self._model.check_thread()
        columns = [self._proxy.columns[key] for key in self.get_column_keys(visible=True)]
        print_table(printer, columns, (self._model.fields_at(i) for i in self._source_rows(scope)))

    def export_pdf(self, path: ExportPath, *, scope: Literal["all", "visible"] = "visible") -> None:
        """Paginate the current visible columns into a PDF."""
        from PySide6.QtPrintSupport import QPrinter

        self._model.check_thread()
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
        printer.setOutputFileName(str(path))
        self.print_table(printer, scope=scope)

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
        self._proxy.view_changed.emit()

    def set_column_stretch(self, column_key: str, enabled: bool = True) -> None:
        """Stretch one column, overriding a fixed width, or release it for manual resizing."""
        self._model.check_thread()
        if type(enabled) is not bool:
            raise TypeError("enabled must be a bool")
        self._view.set_stretch(enabled, index=self._column_indexes[column_key])
        self._proxy.view_changed.emit()

    def set_stretch_columns(self, enabled: bool = True) -> None:
        """Stretch all non-fixed columns or return stretched columns to manual resizing."""
        self._model.check_thread()
        if type(enabled) is not bool:
            raise TypeError("enabled must be a bool")
        self._view.set_stretch(enabled)
        self._proxy.view_changed.emit()

    def reset_column_layout(self) -> None:
        """Restore the original order, visibility and sizing from construction."""
        self._model.check_thread()
        self._view.reset_column_layout()
        self._proxy.view_changed.emit()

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
        self._proxy.view_changed.emit()

    def set_theme(self, theme: ThemeName | ThemeConfig) -> None:
        """Apply a light, dark, system-following or customised theme."""
        self._model.check_thread()
        self._theme.set_theme(theme)
        self._controls.icons()
        if self._frozen:
            self._frozen.sync()

    def import_csv(
        self, path: ExportPath, *, mapping: Mapping[str, str] | None = None, delimiter: str = ","
    ) -> list[RowId]:
        """Append a validated UTF-8 file atomically. Map file headings to field keys."""
        with closing(read_csv(path, delimiter)) as rows:
            return append_file(self._model, rows, mapping)

    def import_excel(
        self,
        path: ExportPath,
        *,
        mapping: Mapping[str, str] | None = None,
        sheet: str | None = None,
    ) -> list[RowId]:
        """Append validated literal cells from the active or named XLSX sheet."""
        with closing(read_excel(path, sheet)) as rows:
            return append_file(self._model, rows, mapping)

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
