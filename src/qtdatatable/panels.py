"""Optional secondary views of the same source IDs and display order."""

from decimal import Decimal
from typing import TYPE_CHECKING, Any

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QPushButton,
    QTableView,
    QTreeWidget,
    QTreeWidgetItem,
    QWidget,
)

from .delegates import DataTableDelegate
from .formatters import format_value
from .view import _TableHeader

if TYPE_CHECKING:
    from .table import DataTable


class FrozenView(QTableView):
    """A clipped, synchronised viewport for leading columns."""

    def __init__(self, table: "DataTable") -> None:
        main = table._view
        super().__init__(main)
        self.main = main
        self.count = 0
        self.setObjectName("frozen")
        self.setHorizontalHeader(_TableHeader(Qt.Orientation.Horizontal, self))
        self.setModel(table._proxy)
        self.setSelectionModel(main.selectionModel())
        self.setSelectionMode(main.selectionMode())
        self.setSelectionBehavior(main.selectionBehavior())
        self.setEditTriggers(main.editTriggers())
        delegate = DataTableDelegate(table._model, table._proxy, table._theme, main)
        delegate.edit_feedback.connect(table._show_edit_feedback)
        self.setItemDelegate(delegate)
        self.clicked.connect(table._on_click)
        self.doubleClicked.connect(table._on_double_click)
        self.setVerticalScrollMode(QAbstractItemView.ScrollMode.ScrollPerPixel)
        self.verticalHeader().hide()
        self.verticalHeader().setMinimumSectionSize(1)
        self.horizontalHeader().setMinimumSectionSize(1)
        self.horizontalHeader().setSectionsClickable(main.horizontalHeader().sectionsClickable())
        self.horizontalHeader().sectionClicked.connect(table._on_header_click)
        self.setShowGrid(False)
        self.setAlternatingRowColors(main.alternatingRowColors())
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        main.verticalScrollBar().valueChanged.connect(self.verticalScrollBar().setValue)
        self.verticalScrollBar().valueChanged.connect(main.verticalScrollBar().setValue)
        main.viewport().installEventFilter(self)
        header = main.horizontalHeader()
        for signal in (
            header.sectionMoved,
            header.sectionResized,
            header.geometriesChanged,
            header.sortIndicatorChanged,
        ):
            signal.connect(self.sync)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize and hasattr(self, "main"):
            self.sync()
        return super().eventFilter(watched, event)

    def sync(self) -> None:
        if not self.count:
            self.hide()
            return
        main = self.main
        header = main.horizontalHeader()
        target = self.horizontalHeader()
        self.verticalHeader().setDefaultSectionSize(main.verticalHeader().defaultSectionSize())
        target.setFixedHeight(header.height())
        for prop in ("inset", "accent", "divider"):
            target.setProperty(prop, header.property(prop))
        target.setSortIndicator(header.sortIndicatorSection(), header.sortIndicatorOrder())
        target.setSortIndicatorShown(header.isSortIndicatorShown())
        width = shown = 0
        for visual in range(header.count()):
            i = header.logicalIndex(visual)
            target.moveSection(target.visualIndex(i), visual)
            visible = not header.isSectionHidden(i) and shown < self.count
            self.setColumnHidden(i, not visible)
            if visible:
                shown += 1
                width += header.sectionSize(i)
                self.setColumnWidth(i, header.sectionSize(i))
        viewport = main.viewport().geometry()
        x = viewport.right() - width + 1 if main.isRightToLeft() else viewport.left()
        self.setGeometry(x, header.y(), width, viewport.height() + header.height())
        self.verticalScrollBar().setValue(main.verticalScrollBar().value())
        self.show()
        self.raise_()


class GroupPanel(QTreeWidget):
    """Expandable summaries use source IDs without injecting summary rows into the model."""

    def __init__(self, table: "DataTable") -> None:
        super().__init__(table)
        self.table = table
        self.key: str | None = None
        self.subtotal: str | None = None
        self.setMaximumHeight(210)
        self._members: list[list[Any]] = []
        self.itemActivated.connect(self.activate)
        self.itemExpanded.connect(self._expand)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.refresh)
        model = table._proxy
        for signal in (
            model.rowsInserted,
            model.rowsRemoved,
            model.dataChanged,
            model.layoutChanged,
            model.modelReset,
        ):
            signal.connect(self.schedule)
        self.hide()

    def schedule(self) -> None:
        if self.key:
            self.timer.start(0)

    def activate(self, item: QTreeWidgetItem) -> None:
        parent = item.parent()
        if parent is None:
            return
        ident = item.data(0, Qt.ItemDataRole.UserRole)
        if ident is None:
            parent.takeChild(parent.indexOfChild(item))
            self._add_details(parent)
        elif self.table.has_row(ident):
            self.table.select_row(ident)

    def _expand(self, parent: QTreeWidgetItem) -> None:
        if parent.parent() is None and not parent.childCount():
            self._add_details(parent)

    def _add_details(self, parent: QTreeWidgetItem) -> None:
        table = self.table
        members = self._members[self.indexOfTopLevelItem(parent)]
        start = parent.childCount()
        columns = [
            table._proxy.columns[k] for k in table.get_column_keys(visible=True) if k != self.key
        ]
        for ident in members[start : start + 200]:
            if not table.has_row(ident):
                continue
            fields = table._model.fields_at(table._model.position(ident))
            detail = "  ·  ".join(format_value(fields.get(c.key), c) for c in columns)
            child = QTreeWidgetItem(parent, [detail, str(ident)])
            child.setData(0, Qt.ItemDataRole.UserRole, ident)
        if start + 200 < len(members):
            QTreeWidgetItem(parent, [self.tr("Show more…")])

    def refresh(self) -> None:
        expanded = set()
        for i in range(self.topLevelItemCount()):
            item = self.topLevelItem(i)
            if item is not None and item.isExpanded():
                expanded.add(item.text(0))
        self.clear()
        self._members.clear()
        self.setVisible(bool(self.key))
        if not self.key:
            return
        t = self.table
        group = t._proxy.columns[self.key]
        total = t._proxy.columns[self.subtotal] if self.subtotal else None
        self.setHeaderLabels(
            [
                group.title or group.key,
                self.tr("Records"),
                self.tr("Subtotal") + " " + (total.title or total.key if total else ""),
            ]
        )
        self.setColumnHidden(2, total is None)
        self.header().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        groups: dict[Any, list[int]] = {}
        for row in t._source_rows("visible"):
            groups.setdefault(t._model.value_at(row, group.key), []).append(row)
        for value, rows in groups.items():
            parent = QTreeWidgetItem(self, [format_value(value, group), str(len(rows))])
            parent.setChildIndicatorPolicy(QTreeWidgetItem.ChildIndicatorPolicy.ShowIndicator)
            self._members.append([t._model.id_at(row) for row in rows])
            amount = Decimal(0)
            if total:
                for row in rows:
                    fields = t._model.fields_at(row)
                    n = fields.get(total.key)
                    if type(n) in (Decimal, int, float) and Decimal(str(n)).is_finite():
                        amount += Decimal(str(n))
                parent.setText(2, format_value(amount, total))
            parent.setExpanded(parent.text(0) in expanded)


class LoadingOverlay(QWidget):
    def __init__(self, table: "DataTable") -> None:
        super().__init__(table._view.viewport())
        self.setObjectName("loadingOverlay")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        layout = QHBoxLayout(self)
        self.label = QLabel(self)
        self.label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.label)
        self.cancel = QPushButton(table.tr("Cancel"), self)
        self.cancel.clicked.connect(table.cancel_load)
        layout.addWidget(self.cancel)
        self.host = table._view.viewport()
        self.host.installEventFilter(self)
        self.hide()

    def position(self) -> None:
        self.adjustSize()
        self.move(self.host.rect().center() - self.rect().center())
        self.raise_()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.Resize and self.isVisible():
            self.position()
        return super().eventFilter(watched, event)
