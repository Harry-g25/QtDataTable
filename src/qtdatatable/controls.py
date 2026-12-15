"""Ribbon, filter editor and shared choice controls owned by the table."""

from collections.abc import Sequence
from typing import TYPE_CHECKING, Any, Literal

from PySide6.QtCore import QModelIndex, QPersistentModelIndex, QPoint, QRect, Qt, QTimer
from PySide6.QtGui import QIcon, QKeySequence, QPainter, QPalette, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QBoxLayout,
    QCalendarWidget,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMenu,
    QPushButton,
    QSizePolicy,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QVBoxLayout,
    QWidget,
)

from .editing import parse_input
from .filters import describe

if TYPE_CHECKING:
    from .table import DataTable

RibbonItem = Literal["search", "filters", "columns"]
DEFAULT_RIBBON: tuple[RibbonItem, ...] = ("search", "filters", "columns")


class _Choices(QStyledItemDelegate):
    def __init__(self, box: QComboBox) -> None:
        super().__init__(box)
        self.box = box

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        opt: Any = QStyleOptionViewItem(option)
        opt.rect = opt.rect.adjusted(20, 0, 0, 0)
        super().paint(painter, opt, index)
        if index.row() == self.box.currentIndex():
            painter.save()
            painter.setPen(self.box.palette().color(QPalette.ColorRole.Text))
            painter.drawText(
                opt.rect.adjusted(-20, 0, 0, 0), int(Qt.AlignmentFlag.AlignVCenter), " ✓"
            )
            painter.restore()


class ChoiceBox(QComboBox):
    """Keep the current choice distinct from the keyboard or mouse highlight."""

    def __init__(self, parent: QWidget) -> None:
        super().__init__(parent)
        self.setView(QListView(self))
        self.setItemDelegate(_Choices(self))

    def paintEvent(self, event: Any) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(QPen(self.palette().color(QPalette.ColorRole.ButtonText), 1.6))
        x = 14 if self.isRightToLeft() else self.width() - 14
        y = self.height() // 2
        painter.drawLine(x - 4, y - 2, x, y + 2)
        painter.drawLine(x, y + 2, x + 4, y - 2)
        painter.end()


class Controls:
    def __init__(self, table: "DataTable", layout: QVBoxLayout, collapse: int | None) -> None:
        self.table = table
        self.collapse = collapse
        self.bar = QWidget(table)
        self.bar.setObjectName("ribbon")
        self.line = QHBoxLayout(self.bar)
        self.line.setContentsMargins(10, 8, 10, 8)
        layout.addWidget(self.bar)
        self.search = QLineEdit(self.bar)
        self.search.setMaximumWidth(310)
        self.search.setMinimumWidth(60)
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(table.tr("Search rows"))
        self.search.setPlaceholderText(table.tr("Search rows"))
        self.search.setToolTip(
            QKeySequence(QKeySequence.StandardKey.Find).toString(
                QKeySequence.SequenceFormat.NativeText
            )
        )
        self.hint = QLabel(self.search.toolTip(), self.search)
        self.hint.setObjectName("findHint")
        self.hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        inner = QHBoxLayout(self.search)
        inner.setContentsMargins(0, 0, 8, 0)
        inner.addStretch()
        inner.addWidget(self.hint, 0, Qt.AlignmentFlag.AlignVCenter)
        self.search.textChanged.connect(self.sync_hint)
        self.glass = self.search.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self.glass.setText(table.tr("Find"))
        self.glass.triggered.connect(self.focus_search)
        self.find = QShortcut(QKeySequence.StandardKey.Find, table)
        self.find.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.find.activated.connect(self.focus_search)
        self.filters = QPushButton(table.tr("Filters"), self.bar)
        self.filters.setCheckable(True)
        self.filters.toggled.connect(self.arrange)
        self.columns = QPushButton(table.tr("Columns"), self.bar)
        self.columns.clicked.connect(self.open_columns)
        self.more = QPushButton("•••", self.bar)
        self.more.setAccessibleName(table.tr("More table actions"))
        self.more.clicked.connect(self.overflow)
        self.widgets: dict[RibbonItem, QWidget] = {
            "search": self.search,
            "filters": self.filters,
            "columns": self.columns,
        }
        self.order: tuple[RibbonItem, ...] = ()
        self.panel = QWidget(table)
        self.panel.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.fields = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.panel)
        self.fields.setContentsMargins(10, 0, 10, 8)
        layout.addWidget(self.panel)
        self.column = ChoiceBox(self.panel)
        for col in table._columns:
            if col.filterable:
                self.column.addItem(col.title or col.key, col.key)
        self.filters.setEnabled(bool(self.column.count()))
        self.mode = ChoiceBox(self.panel)
        for caption, mode in (
            ("Contains", "contains"),
            ("Equals", "exact"),
            ("At least", "min"),
            ("At most", "max"),
        ):
            self.mode.addItem(table.tr(caption), mode)
        self.value = QLineEdit(self.panel)
        self.choice: ChoiceBox | None = None
        self.calendar = QPushButton(table.tr("Date…"), self.panel)
        self.calendar.clicked.connect(self.pick_date)
        self.apply = QPushButton(table.tr("Apply"), self.panel)
        self.apply.setObjectName("primary")
        self.reset = QPushButton(table.tr("Reset"), self.panel)
        self.reset.setObjectName("quiet")
        self.error = QLabel(self.panel)
        self.error.setTextFormat(Qt.TextFormat.PlainText)
        self.error.setProperty("error", True)
        self.error.hide()
        for title, widget in (("Field", self.column), ("Match", self.mode), ("Value", self.value)):
            box = QVBoxLayout()
            label = QLabel(table.tr(title), self.panel)
            label.setBuddy(widget)
            widget.setAccessibleName(label.text())
            box.addWidget(label)
            box.addWidget(widget)
            self.fields.addLayout(box, 1)
        self.input_layout = box
        self.value_label = label
        for button in (self.calendar, self.apply, self.reset):
            self.fields.addWidget(button, 0, Qt.AlignmentFlag.AlignBottom)
        self.fields.addWidget(self.error)
        self.column.currentIndexChanged.connect(self.refresh)
        self.reset.clicked.connect(table.clear_filters)
        self.apply.clicked.connect(self.submit)
        self.value.returnPressed.connect(self.submit)
        self.chips = QWidget(table)
        self.chips.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.tags = QHBoxLayout(self.chips)
        self.tags.setContentsMargins(10, 0, 10, 8)
        layout.addWidget(self.chips)
        self.refresh()
        self.table._model.modelReset.connect(self.refresh)
        self._options_timer = QTimer(table)
        self._options_timer.setSingleShot(True)
        self._options_timer.timeout.connect(self._refresh_badges)
        table._model.rowsInserted.connect(self._schedule_badges)
        table._model.rowsRemoved.connect(self._schedule_badges)
        table._model.dataChanged.connect(self._schedule_badges)

    def _schedule_badges(self) -> None:
        column = self.table._proxy.columns.get(self.column.currentData())
        if column and column.type == "badge" and not column.choices:
            self._options_timer.start(0)

    def _refresh_badges(self) -> None:
        key = self.column.currentData()
        column = self.table._proxy.columns.get(key)
        if not column or column.type != "badge" or column.choices:
            return
        previous = self.choice.currentData() if self.choice and not self.choice.isHidden() else None
        self.refresh()
        if self.choice and previous is not None:
            index = self.choice.findData(previous)
            if index >= 0:
                self.choice.setCurrentIndex(index)

    def icons(self) -> None:
        for item, control in self.widgets.items():
            pixmap = QPixmap(36, 36)
            pixmap.fill(Qt.GlobalColor.transparent)
            painter = QPainter(pixmap)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(QPen(self.table._theme.focus, 3))
            if item == "search":
                painter.drawEllipse(5, 5, 19, 19)
                painter.drawLine(21, 21, 31, 31)
            elif item == "columns":
                painter.drawRoundedRect(QRect(4, 5, 28, 26), 3, 3)
                for x in (14, 23):
                    painter.drawLine(x, 5, x, 31)
            else:
                for x, y in ((13, 11), (23, 25)):
                    painter.drawLine(3, y, x - 4, y)
                    painter.drawLine(x + 4, y, 33, y)
                    painter.drawEllipse(QPoint(x, y), 4, 4)
            painter.end()
            pixmap.setDevicePixelRatio(2)
            if isinstance(control, QPushButton):
                control.setIcon(QIcon(pixmap))
            else:
                self.glass.setIcon(QIcon(pixmap))

    def set_order(self, items: Sequence[RibbonItem]) -> None:
        if isinstance(items, (str, bytes)) or not isinstance(items, Sequence):
            raise TypeError("ribbon must be a sequence of control names")
        order = tuple(items)
        for name in order:
            if name not in DEFAULT_RIBBON:
                raise ValueError(f"Unknown ribbon item: {name!r}")
        if len(set(order)) != len(order):
            raise ValueError("Each ribbon item can appear only once")
        self.order = order
        self.find.setEnabled("search" in order)
        while self.line.count():
            self.line.takeAt(0)
        previous = None
        for name in order:
            if name == "columns" and name == order[-1]:
                self.line.addStretch()
            widget = self.widgets[name]
            self.line.addWidget(widget)
            if previous:
                QWidget.setTabOrder(previous, widget)
            previous = widget
        if order and order[-1] != "columns":
            self.line.addStretch()
        self.line.addWidget(self.more)
        self.bar.setVisible(bool(order))
        self.arrange()

    def arrange(self) -> None:
        width = self.table.width()
        self.sync_hint()
        auto = self.collapse is not None and width >= self.collapse
        overflow = (
            len(self.order) > 1
            and width < (430 if len(self.order) == 3 else 270)
            and self.collapse is None
        )
        for key, widget in self.widgets.items():
            widget.setVisible(
                key in self.order
                and not (key == "filters" and auto)
                and not (overflow and key != "search")
            )
        self.more.setVisible(overflow)
        self.panel.setVisible(
            "filters" in self.order
            and self.filters.isEnabled()
            and (auto or self.filters.isChecked())
        )
        self.fields.setDirection(
            QBoxLayout.Direction.TopToBottom if width < 550 else QBoxLayout.Direction.LeftToRight
        )
        self.chips.setVisible("filters" in self.order and bool(self.table._proxy.filters))

    def sync_hint(self) -> None:
        self.hint.setVisible(not self.search.text() and self.table.width() >= 500)

    def focus_search(self) -> None:
        self.search.setFocus()
        self.search.selectAll()

    def overflow(self) -> None:
        menu = QMenu(self.bar)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        for name in self.order:
            if name == "columns":
                menu.addAction(self.columns.text(), self.open_columns)
            if name == "filters":
                menu.addAction(self.filters.text(), self.filters.click)
        menu.popup(self.more.mapToGlobal(self.more.rect().bottomLeft()))

    def open_columns(self) -> None:
        anchor = self.columns if self.columns.isVisible() else self.more
        menu = QMenu(self.bar)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.table._populate_columns(menu)
        point = anchor.rect().bottomLeft()
        if anchor.x() > self.bar.width() // 2:
            point.setX(anchor.width() - menu.sizeHint().width())
        menu.popup(anchor.mapToGlobal(point))

    def pick_date(self) -> None:
        picker = QCalendarWidget(self.panel)
        picker.setWindowFlags(Qt.WindowType.Popup)
        picker.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        picker.clicked.connect(lambda day: self.value.setText(day.toString(Qt.DateFormat.ISODate)))
        picker.clicked.connect(picker.close)
        picker.move(self.calendar.mapToGlobal(self.calendar.rect().bottomLeft()))
        picker.show()

    def refresh(self) -> None:
        proxy = self.table._proxy
        count = proxy.filter_count()
        self.reset.setEnabled(bool(count))
        self.reset.setText(self.table.tr("Reset") + (f" ({count})" if count else ""))
        self.error.hide()
        self.value.setAccessibleDescription("")
        while self.tags.count():
            item = self.tags.takeAt(0)
            assert item is not None
            widget = item.widget()
            if widget:
                widget.hide()
                widget.deleteLater()
        for i, expr in enumerate(proxy.filters):
            button = QPushButton(describe(expr, proxy.columns) + "  ×", self.chips)
            button.setToolTip(button.text())
            button.clicked.connect(lambda checked=False, n=i: self.remove(n))
            self.tags.addWidget(button)
        if count:
            clear = QPushButton(self.table.tr("Clear all"), self.chips)
            clear.clicked.connect(self.table.clear_filters)
            self.tags.addWidget(clear)
            self.tags.addStretch()
        self.arrange()
        if not self.column.count():
            return
        key = self.column.currentData()
        col = proxy.columns[key]
        value, mode, placeholder = proxy.filter_input(key)
        self.value.setText(value)
        self.value.setPlaceholderText(placeholder)
        unit = (
            col.currency_symbol
            if col.type == "currency"
            else "%"
            if col.type == "percentage" and col.percentage_input == "points"
            else ""
        )
        self.value_label.setText(self.table.tr("Value") + (f" ({unit})" if unit else ""))
        self.calendar.setVisible(col.type == "date")
        options = dict(col.choices)
        if col.type == "boolean":
            options = {True: self.table.tr("Yes"), False: self.table.tr("No")}
        elif col.type == "badge" and not options:
            options = {v: str(v) for v in self.table.get_column_values(key) if v is not None}
        if options:
            if self.choice is None:
                self.choice = ChoiceBox(self.panel)
                self.choice.setAccessibleName(self.table.tr("Filter value"))
                self.input_layout.addWidget(self.choice)
            self.value_label.setBuddy(self.choice)
            self.choice.clear()
            self.choice.addItem(self.table.tr("Any"), None)
            for raw, label in options.items():
                self.choice.addItem(label, raw)
                if str(raw) == value:
                    self.choice.setCurrentIndex(self.choice.count() - 1)
            mode = "exact"
        if not options:
            self.value_label.setBuddy(self.value)
        self.mode.setCurrentIndex(self.mode.findData(mode))
        self.mode.setEnabled(not options)
        self.value.setVisible(not options)
        if self.choice:
            self.choice.setVisible(bool(options))

    def remove(self, i: int) -> None:
        filters = self.table._proxy.filters.copy()
        filters.pop(i)
        self.table.set_filters(filters)

    def submit(self) -> None:
        key = self.column.currentData()
        mode = self.mode.currentData()
        value: Any = self.value.text()
        try:
            if self.choice and not self.choice.isHidden():
                value = self.choice.currentData()
            elif value and mode != "contains":
                value = parse_input(value, self.table._proxy.columns[key])
            if mode in ("min", "max") and value not in ("", None):
                self.table.set_range_filter(
                    key,
                    minimum=value if mode == "min" else None,
                    maximum=value if mode == "max" else None,
                )
            else:
                self.table.set_filter(
                    key,
                    None if value == "" else value,
                    mode="contains" if mode == "contains" else "exact",
                )
        except (ValueError, TypeError) as error:
            self.error.setText(str(error))
            self.error.show()
            self.value.setAccessibleDescription(str(error))
            self.value.setFocus()
