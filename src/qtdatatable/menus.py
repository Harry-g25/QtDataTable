"""Header and column chooser menus with shared visibility actions."""

from typing import TYPE_CHECKING, Any

from PySide6.QtCore import (
    QAbstractListModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QLineEdit,
    QListView,
    QMenu,
    QPushButton,
    QVBoxLayout,
    QWidget,
    QWidgetAction,
)

from .filters import Filter, exact_match
from .formatters import format_value

if TYPE_CHECKING:
    from .table import DataTable


def populate_values(table: "DataTable", menu: QMenu, key: str) -> None:
    column = table._proxy.columns[key]
    menu.addAction(table.tr("Clear filter"), lambda: table.set_filter(key, None))
    if column.type in ("date", "datetime"):
        for days in (7, 30, 90):
            menu.addAction(table.tr("Last %d days") % days).triggered.connect(
                lambda checked=False, n=days: apply_filter(Filter(key, "last_days", n))
            )
    menu.addSeparator()
    values = list({(isinstance(v, bool), v): v for v in table.get_column_values(key)}.values())
    options: list[tuple[Any, QAction]] = []
    active = next((f for f in table._proxy.filters if isinstance(f, Filter) and f.key == key), None)

    def apply_filter(expr: Filter | None) -> None:
        table._proxy.change_filter(key, expr)
        table._refresh_filter_controls()

    def choose() -> None:
        selected = [v for v, action in options if action.isChecked()]
        apply_filter(Filter(key, "in", selected) if selected else None)

    def checked(value: Any) -> bool:
        if active is None:
            return False
        if active.op == "in":
            return any(exact_match(value, v) for v in active.value)
        return active.op == "exact" and exact_match(value, active.value)

    if len(values) > 30:
        widget = QWidget(menu)
        layout = QVBoxLayout(widget)
        search = QLineEdit(widget)
        search.setPlaceholderText(table.tr("Search values"))
        search.setAccessibleName(search.placeholderText())
        layout.addWidget(search)
        view = QListView(widget)
        view.setUniformItemSizes(True)
        view.setFixedSize(290, 250)
        model = _Values(table, key, values, view)
        model.checked = {i for i, value in enumerate(values) if checked(value)}
        proxy = QSortFilterProxyModel(view)
        proxy.setSourceModel(model)
        proxy.setFilterCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        search.textChanged.connect(proxy.setFilterFixedString)
        view.setModel(proxy)
        layout.addWidget(view)
        apply = QPushButton(table.tr("Apply"), widget)

        def submit() -> None:
            selected = [values[i] for i in sorted(model.checked)]
            apply_filter(Filter(key, "in", selected) if selected else None)
            menu.close()

        apply.clicked.connect(submit)
        layout.addWidget(apply)
        container = QWidgetAction(menu)
        container.setDefaultWidget(widget)
        menu.addAction(container)
        return

    for value in values:
        action = menu.addAction(
            format_value(value, column) if value is not None else table.tr("Missing")
        )
        action.setCheckable(True)
        action.setChecked(checked(value))
        options.append((value, action))
        action.toggled.connect(choose)


_ROOT = QModelIndex()


class _Values(QAbstractListModel):
    """Only format the visible options until a search asks for the rest."""

    def __init__(self, table: "DataTable", key: str, values: list[Any], parent: QListView):
        super().__init__(parent)
        self.column = table._proxy.columns[key]
        self.values = values
        self.checked: set[int] = set()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = _ROOT) -> int:
        return 0 if parent.isValid() else len(self.values)

    def flags(self, index: QModelIndex | QPersistentModelIndex) -> Qt.ItemFlag:
        return super().flags(index) | Qt.ItemFlag.ItemIsUserCheckable

    def data(
        self, index: QModelIndex | QPersistentModelIndex, role: int = Qt.ItemDataRole.DisplayRole
    ) -> Any:
        if not index.isValid():
            return None
        if role == Qt.ItemDataRole.CheckStateRole:
            return Qt.CheckState.Checked if index.row() in self.checked else Qt.CheckState.Unchecked
        if role == Qt.ItemDataRole.DisplayRole:
            value = self.values[index.row()]
            return format_value(value, self.column) if value is not None else self.tr("Missing")
        return None

    def setData(
        self,
        index: QModelIndex | QPersistentModelIndex,
        value: Any,
        role: int = Qt.ItemDataRole.EditRole,
    ) -> bool:
        if not index.isValid() or role != Qt.ItemDataRole.CheckStateRole:
            return False
        if value in (Qt.CheckState.Checked, Qt.CheckState.Checked.value):
            self.checked.add(index.row())
        else:
            self.checked.discard(index.row())
        self.dataChanged.emit(index, index, [role])
        return True


def open_column_menu(table: "DataTable", index: int, position: QPoint) -> None:
    menu = QMenu(table)
    menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
    if table._interactive_sort:
        if 0 <= index < len(table._columns) and table._columns[index].sortable:
            key = table._columns[index].key
            menu.addAction(table.tr("Sort ascending"), lambda: table.sort_by(key))
            menu.addAction(table.tr("Sort descending"), lambda: table.sort_by(key, ascending=False))
        clear_sort = menu.addAction(table.tr("Clear sort"), table.clear_sort)
        clear_sort.setEnabled(table._proxy.sortColumn() >= 0)
    copy = menu.addAction(table.tr("Copy selected rows"), lambda: table.copy_selected_rows())
    copy.setEnabled(table._view.selectionModel().hasSelection())
    if any(table._model.editable_columns):
        menu.addAction(table.tr("Find and replace…"), table.show_find_replace)
    if 0 <= index < len(table._columns):
        stretch = menu.addAction(table.tr("Stretch column"))
        stretch.setCheckable(True)
        stretch.setChecked(table._view.is_stretched(index))
        stretch.toggled.connect(
            lambda checked: table.set_column_stretch(table._columns[index].key, checked)
        )
    if 0 <= index < len(table._columns) and table._columns[index].filterable:
        column = table._columns[index]
        filters = menu.addMenu(table.tr("Filter values"))

        def build_filters() -> None:
            if filters.isEmpty():
                populate_values(table, filters, column.key)

        filters.aboutToShow.connect(build_filters)
    menu.addSeparator()
    table._populate_columns(menu.addMenu(table.tr("Columns")), reset=False)
    menu.addAction(table.tr("Reset column layout"), table.reset_column_layout)
    menu.popup(position)


def populate_columns(table: "DataTable", visibility: QMenu, *, reset: bool = True) -> None:
    shown = sum(not table._view.isColumnHidden(i) for i in range(len(table._columns)))
    for i, column in enumerate(table._columns):
        visible = not table._view.isColumnHidden(i)
        action = visibility.addAction(column.title or column.key)
        action.setCheckable(True)
        action.setChecked(visible)
        action.setEnabled(not visible or shown > 1)
        action.toggled.connect(
            lambda checked, column_key=column.key: (
                table.show_column(column_key) if checked else table.hide_column(column_key)
            )
        )
    if reset:
        visibility.addSeparator()
        visibility.addAction(table.tr("Reset column layout"), table.reset_column_layout)
