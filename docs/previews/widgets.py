"""Interactive design study. Run with PySide6 and the local QtDataTable installed."""

import argparse
import sys
from collections.abc import Sequence
from decimal import Decimal, InvalidOperation
from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Literal

from PySide6.QtCore import (
    QAbstractItemModel,
    QModelIndex,
    QPersistentModelIndex,
    QPoint,
    QRectF,
    QSize,
    Qt,
    QThread,
    Signal,
)
from PySide6.QtGui import QColor, QIcon, QKeySequence, QPainter, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListView,
    QMenu,
    QPushButton,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QTableView,
    QVBoxLayout,
    QWidget,
)

from qtdatatable import Column, DataTable, ThemeConfig

Index = QModelIndex | QPersistentModelIndex
RibbonItem = Literal["search", "filters", "columns"]
DEFAULT_RIBBON: tuple[RibbonItem, ...] = ("search", "filters", "columns")

JOBS = [
    ("J-1024", "Afon Electrical", "Completed", "9875.00", True),
    ("J-1025", "Northfield Engineering", "In Progress", "14520.50", False),
    ("J-1026", "Meridian Housing", "Pending", "2180.00", False),
    ("J-1027", "Penarth Facilities", "Failed", "3600.00", False),
    ("J-1028", "Cwm Valley Construction", "Cancelled", "11675.25", False),
    ("J-1029", "Westbrook Logistics", "In Progress", "8240.00", True),
    ("J-1030", "Harbour Engineering", "Completed", "6290.00", True),
    ("J-1031", "Bryn Industrial Services", "In Progress", "18430.75", True),
    ("J-1032", "Llandaff Properties", "Pending", "3750.00", False),
]
STATUSES = {
    "Pending": "#DF970D",
    "In Progress": "#4481F6",
    "Completed": "#12A37E",
    "Failed": "#E44E61",
    "Cancelled": "#8995A8",
}
TITLES = {
    "job": "Job no.",
    "customer": "Customer",
    "status": "Status",
    "approved": "Approved",
    "value": "Job value",
}

# Small local vector assets let Qt render the same marks at any display scale.
PATHS = {
    "search": "M16 16l5 5 M18 10.5a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0",
    "filters": "M3 7h3m5 0h10M3 17h10m5 0h3 M11 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 0 1 5 0 M18 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0",
    "columns": "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2M9 4v16M15 4v16",
    "down": "M6 9l6 6 6-6",
    "tick": "M5 12l4.5 4.5L19 7",
    "clear": "M6 6l12 12M6 18L18 6",
}


def icons(folder: Path, ink: str, blue: str) -> dict[str, QIcon]:
    def save(name: str, shape: str, width: int = 24, height: int = 24) -> QIcon:
        path = folder / f"{name}.svg"
        path.write_text(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">{shape}</svg>',
            encoding="utf-8",
        )
        return QIcon(str(path))

    result = {}
    for key, path in PATHS.items():
        colour = blue if key in ("tick", "filters") else ink
        result[key] = save(
            key,
            f'<path d="{path}" stroke="{colour}" stroke-width="2" fill="none" stroke-linecap="round" stroke-linejoin="round"/>',
        )
    for i, (status, colour) in enumerate(STATUSES.items()):
        result[status] = save(
            f"status{i}", f'<circle cx="8" cy="8" r="5" fill="{colour}"/>', 16, 16
        )
    return result


class ChoiceRows(QStyledItemDelegate):
    """Keep the chosen value marked while the cursor moves over other options."""

    def __init__(self, combo: QComboBox, tick: QIcon) -> None:
        super().__init__(combo)
        self.combo = combo
        self.tick = tick

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: Index,
    ) -> None:
        super().paint(painter, option, index)
        if index.row() == self.combo.currentIndex():
            rect = option.rect
            self.tick.paint(painter, rect.right() - 26, rect.center().y() - 8, 17, 17)


def style_choices(combo: QComboBox, artwork: dict[str, QIcon]) -> None:
    delegate = combo.itemDelegate()
    if not isinstance(delegate, ChoiceRows):
        combo.setView(QListView())
        combo.view().window().setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        combo.setItemDelegate(ChoiceRows(combo, artwork["tick"]))
        combo.setIconSize(QSize(16, 16))
    else:
        delegate.tick = artwork["tick"]
    for i in range(combo.count()):
        if combo.itemText(i) in STATUSES:
            combo.setItemIcon(i, artwork[combo.itemText(i)])


class StatusEditor(QStyledItemDelegate):
    """Draw a compact status label. Create a native picker only while editing."""

    def __init__(self, view: QTableView) -> None:
        super().__init__(view)
        self.artwork: dict[str, QIcon] = {}
        self.dark = False

    def initStyleOption(self, option: QStyleOptionViewItem, index: Index) -> None:
        super().initStyleOption(option, index)
        option.text = ""

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        super().paint(painter, option, index)
        label = str(index.data())
        mark = QColor(STATUSES[label])
        painter.save()
        painter.setClipRect(option.rect)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        font = option.font
        font.setPixelSize(13)
        painter.setFont(font)
        rect = option.rect.adjusted(13, 0, -8, 0)
        text = painter.fontMetrics().elidedText(
            label, Qt.TextElideMode.ElideRight, max(0, rect.width() - 30)
        )
        pill = QRectF(
            rect.x(), rect.center().y() - 11, painter.fontMetrics().horizontalAdvance(text) + 30, 23
        )
        painter.setPen(Qt.PenStyle.NoPen)
        tint = QColor(mark)
        tint.setAlpha(48 if self.dark else 32)
        painter.setBrush(tint)
        painter.drawRoundedRect(pill, 11, 11)
        self.artwork[label].paint(painter, rect.x() + 4, rect.center().y() - 8, 16, 16)
        painter.setPen(QColor("#E9F1FF" if self.dark else "#1B304B"))
        painter.drawText(
            rect.adjusted(21, 0, 0, 0),
            Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
            text,
        )
        painter.restore()

    def createEditor(
        self, parent: QWidget, option: QStyleOptionViewItem, index: Index
    ) -> QComboBox:
        combo = QComboBox(parent)
        combo.setAccessibleName("Job status")
        combo.addItems(list(STATUSES))
        style_choices(combo, self.artwork)
        combo.activated.connect(lambda: self.commitData.emit(combo))
        combo.activated.connect(lambda: self.closeEditor.emit(combo))
        return combo

    def setEditorData(self, editor: QWidget, index: Index) -> None:
        if isinstance(editor, QComboBox):
            editor.setCurrentText(index.data(Qt.ItemDataRole.EditRole))

    def setModelData(self, editor: QWidget, model: QAbstractItemModel, index: Index) -> None:
        if isinstance(editor, QComboBox):
            model.setData(index, editor.currentText(), Qt.ItemDataRole.EditRole)


class PreviewTable(DataTable):
    """Synchronise the external controls with the built-in no-matches action."""

    cleared = Signal()

    def clear_search_and_filters(self) -> None:
        super().clear_search_and_filters()
        self.cleared.emit()


class WidgetPreview(QWidget):
    """Try a developer-configured ribbon with a fixed theme and density."""

    def __init__(
        self,
        assets: Path,
        *,
        ribbon: Sequence[RibbonItem] = DEFAULT_RIBBON,
        theme: Literal["light", "dark"] = "light",
        compact: bool = False,
    ) -> None:
        super().__init__()
        if theme not in ("light", "dark"):
            raise ValueError("theme must be 'light' or 'dark'")
        if type(compact) is not bool:
            raise TypeError("compact must be a bool")
        self.setWindowTitle("QtDataTable · Widget preview")
        self.setObjectName("demo")
        self.resize(940, 598)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self._ribbon: tuple[RibbonItem, ...] = ()
        self._ribbon_widget = QWidget(self)
        self.bar = QHBoxLayout(self._ribbon_widget)
        layout.addWidget(self._ribbon_widget)
        self.search = QLineEdit(self._ribbon_widget)
        self.search.setPlaceholderText("Search jobs")
        self.search.setAccessibleName("Search jobs")
        self.search.setMaximumWidth(310)
        self.search.setMinimumWidth(170)
        self.magnifier = self.search.addAction(QIcon(), QLineEdit.ActionPosition.LeadingPosition)
        self.magnifier.setText("Find")
        self.clear = self.search.addAction(QIcon(), QLineEdit.ActionPosition.TrailingPosition)
        self.clear.setText("Clear search")
        self.clear.setVisible(False)
        self.clear.triggered.connect(self.search.clear)
        self.search.textChanged.connect(lambda text: self.clear.setVisible(bool(text)))
        shortcut = QKeySequence(QKeySequence.StandardKey.Find).toString(
            QKeySequence.SequenceFormat.NativeText
        )
        hint = QLabel(shortcut)
        hint.setObjectName("hint")
        hint.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.search.textChanged.connect(lambda text: hint.setVisible(not text))
        search_layout = QHBoxLayout(self.search)
        search_layout.setContentsMargins(0, 0, 8, 0)
        search_layout.addStretch()
        search_layout.addWidget(hint, 0, Qt.AlignmentFlag.AlignVCenter)
        self._find = QShortcut(QKeySequence.StandardKey.Find, self)
        self._find.activated.connect(self.search.setFocus)
        self._find.activated.connect(self.search.selectAll)
        self.magnifier.triggered.connect(self.search.setFocus)
        self.filters = QPushButton(" Filters", self._ribbon_widget)
        self.filters.setCheckable(True)
        self.filters.setChecked(True)
        self.columns = QPushButton(" Columns", self._ribbon_widget)
        self._controls: dict[RibbonItem, QWidget] = {
            "search": self.search,
            "filters": self.filters,
            "columns": self.columns,
        }

        self.panel = QFrame()
        self.panel.setObjectName("filters")
        layout.addWidget(self.panel)
        self.filters.toggled.connect(self._sync_filter_panel)
        grid = QGridLayout(self.panel)
        self.grid = grid
        self.status = QComboBox()
        self.status.addItem("Any status")
        for status in STATUSES:
            self.status.addItem(status, status)
        self.approved = QComboBox()
        self.approved.addItem("Either")
        self.approved.addItem("Yes", True)
        self.approved.addItem("No", False)
        self.minimum = QLineEdit()
        self.minimum.setPlaceholderText("0.00")
        for i, (caption, field) in enumerate(
            (
                ("Status", self.status),
                ("Approved", self.approved),
                ("Minimum value (£)", self.minimum),
            )
        ):
            label = QLabel(caption)
            label.setBuddy(field)
            field.setAccessibleName(caption)
            grid.addWidget(label, 0, i)
            grid.addWidget(field, 1, i)
            grid.setColumnStretch(i, 4 if i == 0 else 3)
        self.apply_button = QPushButton("Apply filters")
        self.apply_button.setObjectName("primary")
        self.reset = QPushButton("Reset")
        self.reset.setObjectName("quiet")
        grid.addWidget(self.apply_button, 1, 3)
        grid.addWidget(self.reset, 1, 4)
        self.message = QLabel()
        self.message.setObjectName("error")
        self.message.hide()
        grid.addWidget(self.message, 2, 2, 1, 3)

        self.table = PreviewTable(
            columns=[
                Column("job").title("Job no.").width(105),
                Column("customer").title("Customer").stretch().min_width(180),
                Column("status").title("Status").badge().editable().width(156),
                Column("approved").title("Approved").boolean().editable().width(123),
                Column("value").title("Job value").currency().editable().width(146),
            ],
            data=[
                dict(job=j, customer=c, status=s, value=Decimal(v), approved=a)
                for j, c, s, v, a in JOBS
            ],
            row_key="job",
            searchable=False,
            ribbon=(),
            selection_mode="multiple",
            alternating_rows=True,
            accessible_name="Jobs",
        )
        self.table.set_column_delegate("status", self.make_status_editor)
        layout.addWidget(self.table, 1)
        self.table.cleared.connect(self.search.clear)
        self.table.cleared.connect(self.reset_filters)
        self.menu = QMenu(self)
        self.menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.columns.clicked.connect(self.open_columns)
        self.search.textChanged.connect(self.table.search)
        self.apply_button.clicked.connect(self.apply_filters)
        self.minimum.returnPressed.connect(self.apply_filters)
        self.minimum.textChanged.connect(self.clear_error)
        self.reset.clicked.connect(self.reset_filters)
        self.set_ribbon(ribbon)
        self._apply_style(assets, dark=theme == "dark", small=compact)

    @property
    def ribbon(self) -> tuple[RibbonItem, ...]:
        """Return the configured controls in visual order."""
        return self._ribbon

    def set_ribbon(self, items: Sequence[RibbonItem]) -> None:
        """Show an ordered subset of controls, or hide the ribbon with an empty sequence.

        Hiding a control keeps the current search, filter values and panel state.
        """
        if QThread.currentThread() != self.thread():
            raise RuntimeError("Configure the ribbon on the GUI thread")
        if isinstance(items, (str, bytes)) or not isinstance(items, Sequence):
            raise TypeError("ribbon must be a sequence of control names")
        order = tuple(items)
        for name in order:
            if name not in DEFAULT_RIBBON:
                raise ValueError(f"Unknown ribbon item: {name!r}")
        if len(set(order)) != len(order):
            raise ValueError("Each ribbon item can appear only once")

        self._ribbon = order
        if "columns" not in order:
            self.menu.close()
        self._find.setEnabled("search" in order)
        self._sync_filter_panel()
        while self.bar.count():
            self.bar.takeAt(0)
        for name, widget in self._controls.items():
            widget.setVisible(name in order)
        previous = None
        for name in order:
            if name == "columns" and name == order[-1]:
                self.bar.addStretch()
            widget = self._controls[name]
            self.bar.addWidget(widget)
            if previous is not None:
                QWidget.setTabOrder(previous, widget)
            previous = widget
        if order and order[-1] != "columns":
            self.bar.addStretch()
        self._ribbon_widget.setVisible(bool(order))

    def add_ribbon_item(self, item: RibbonItem) -> None:
        """Append an absent control without rebuilding the table."""
        if item not in self.ribbon:
            self.set_ribbon((*self.ribbon, item))

    def remove_ribbon_item(self, item: RibbonItem) -> None:
        """Hide one control, leaving its current values intact."""
        if item not in DEFAULT_RIBBON:
            raise ValueError(f"Unknown ribbon item: {item!r}")
        if item in self.ribbon:
            self.set_ribbon(tuple(name for name in self.ribbon if name != item))

    def _sync_filter_panel(self) -> None:
        self.panel.setVisible("filters" in self.ribbon and self.filters.isChecked())

    def make_status_editor(self, view: QTableView) -> StatusEditor:
        self.status_editor = StatusEditor(view)
        return self.status_editor

    def open_columns(self) -> None:
        self.menu.clear()
        visible = self.table.get_column_keys(visible=True)
        for key, title in TITLES.items():
            action = self.menu.addAction(title)
            action.setCheckable(True)
            action.setChecked(key in visible)
            action.setEnabled(visible != [key])
            action.toggled.connect(partial(self.toggle_column, key))
        self.menu.addSeparator()
        self.menu.addAction("Reset layout", self.table.reset_column_layout)
        self.menu.ensurePolished()
        # Align the popup with the button's outer edge when the ribbon is reordered.
        right = self.columns.x() > self._ribbon_widget.width() // 2
        x = self.columns.width() - self.menu.sizeHint().width() if right else 0
        self.menu.popup(self.columns.mapToGlobal(QPoint(x, self.columns.height() + 5)))

    def toggle_column(self, key: str, visible: bool) -> None:
        if visible:
            self.table.show_column(key)
        else:
            self.table.hide_column(key)

    def clear_error(self) -> None:
        self.message.hide()
        self.minimum.setAccessibleDescription("")
        self.minimum.setStyleSheet("")

    def apply_filters(self) -> None:
        raw = self.minimum.text().strip()
        try:
            amount = Decimal(raw) if raw else None
            if amount is not None and (not amount.is_finite() or amount < 0):
                raise ValueError
        except (ValueError, InvalidOperation):
            msg = "Enter an amount of 0 or more."
            self.message.setText(msg)
            self.message.show()
            self.minimum.setAccessibleDescription(msg)
            self.minimum.setStyleSheet("QLineEdit {border:2px solid #E24B63;}")
            self.minimum.setFocus()
            return
        self.table.set_filter("status", self.status.currentData())
        self.table.set_filter("approved", self.approved.currentData())
        if amount is None:
            self.table.set_filter("value", None)
        else:
            self.table.set_range_filter("value", minimum=amount)
        count = sum(
            v is not None for v in (self.status.currentData(), self.approved.currentData(), amount)
        )
        self.filters.setText(f" Filters ({count})" if count else " Filters")

    def reset_filters(self) -> None:
        self.minimum.clear()
        self.status.setCurrentIndex(0)
        self.approved.setCurrentIndex(0)
        self.apply_filters()

    def _apply_style(self, assets: Path, *, dark: bool, small: bool) -> None:
        bg, field, panel, fg, muted, border, accent, active, dim, bad = (
            (
                "#181E28",
                "#212936",
                "#1C2430",
                "#ECF1FC",
                "#B2BED0",
                "#404C5F",
                "#98BCFF",
                "#253D62",
                "#637288",
                "#FFA8B4",
            )
            if dark
            else (
                "#FFFFFF",
                "#FFFFFF",
                "#F7F9FC",
                "#182738",
                "#52647D",
                "#D2DBE7",
                "#1B58C8",
                "#EAF2FF",
                "#99A9BE",
                "#B42143",
            )
        )
        folder = assets / ("dark" if dark else "light")
        folder.mkdir(exist_ok=True)
        artwork = icons(folder, muted, accent)
        self.magnifier.setIcon(artwork["search"])
        self.clear.setIcon(artwork["clear"])
        self.columns.setIcon(artwork["columns"])
        self.filters.setIcon(artwork["filters"])
        self.status_editor.artwork = artwork
        self.status_editor.dark = dark
        for combo in (self.approved, self.status):
            style_choices(combo, artwork)
        h = 32 if small else 38
        pad = 12 if small else 18
        self.bar.setContentsMargins(pad, pad - 2, pad, pad - 2)
        self.bar.setSpacing(10)
        self.grid.setContentsMargins(pad, 10 if small else 14, pad, 12 if small else 16)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(6)
        for button in (self.filters, self.columns):
            button.setIconSize(QSize(18, 18))
        url = folder.as_posix()
        controls = f"""
        QLineEdit, QComboBox, QPushButton {{
            color:{fg}; background:{field}; border:1px solid {border}; border-radius:7px;
            padding:0 12px; min-height:{h - 2}px; font-size:14px;
            selection-color:{fg}; selection-background-color:{active};
        }}
        QLineEdit:hover, QComboBox:hover, QPushButton:hover {{border-color:{dim};}}
        QLineEdit:focus, QComboBox:focus, QPushButton:focus {{
            border:2px solid {accent}; padding:0 11px; min-height:{h - 4}px;
        }}
        QPushButton {{font-weight:500;}}
        QPushButton:hover {{background:{panel};}}
        QPushButton:checked, QPushButton:pressed {{background:{active};color:{accent};border-color:{active};}}
        QPushButton:checked:focus {{border-color:{accent};}}
        QPushButton#primary {{background:#2662D9;color:white;border-color:#2662D9;}}
        QPushButton#primary:hover {{background:#1A53C5;}}
        QPushButton#primary:pressed {{background:#1645A2;}}
        QPushButton#primary:focus {{border-color:{fg};}}
        QPushButton#quiet {{color:{muted};border-color:transparent;background:transparent;}}
        QPushButton#quiet:hover {{background:{active};color:{accent};}}
        QPushButton#quiet:focus {{border-color:{accent};}}
        QComboBox {{padding-right:30px;combobox-popup:0;}}
        QComboBox:focus {{padding-right:29px;}}
        QComboBox:on {{border-color:{accent};}}
        QComboBox::drop-down {{border:0; width:32px;}}
        QComboBox::down-arrow {{image:url("{url}/down.svg"); width:16px; height:16px;}}
        QComboBox QAbstractItemView {{
            background:{field};color:{fg};outline:none; border:1px solid {border};border-radius:8px;
            padding:4px; selection-background-color:{active};selection-color:{accent};
        }}
        QComboBox QAbstractItemView::item {{min-height:{h}px;padding:0 28px 0 7px;border-radius:5px;}}
        QComboBox QAbstractItemView::item:selected {{color:{accent};background:{active};}}
        QMenu {{background:{field};color:{fg};padding:5px;border:1px solid {border};font-size:14px;border-radius:8px;}}
        QMenu::item {{padding:8px 30px 8px 32px; min-width:114px;border-radius:5px;}}
        QMenu::item:selected {{background:{active};color:{accent};}}
        QMenu::indicator {{width:17px;height:17px;left:7px;}}
        QMenu::indicator:checked {{image:url("{url}/tick.svg");}}
        QMenu::separator {{height:1px;background:{border};margin:5px 8px;}}
        QMenu::item:disabled {{color:{dim};}}
        """
        self.setStyleSheet(
            controls
            + f"""
        QWidget#demo {{background:{bg};}}
        QFrame#filters {{background:{panel};border-top:1px solid {border};}}
        QLabel {{font-size:13px;font-weight:500;color:{muted};}}
        QLabel#hint {{border:1px solid {border};border-radius:4px;font-size:11px;padding:1px 5px;background:{panel};}}
        QLabel#error {{color:{bad};}}
        """
        )
        self.table.set_theme(
            ThemeConfig(
                mode="dark" if dark else "light",
                row_height=34 if small else 44,
                background=bg,
                alternate=panel,
                header_background=panel,
                header_text=muted,
                selected=active,
                focus=accent,
                text=fg,
                cell_padding=10,
                header_padding=6 if small else 9,
            )
        )
        self.table.setStyleSheet(
            self.table.styleSheet()
            + controls
            + f"""
        QLabel {{color:{muted};}}
        QLabel[error="true"] {{color:{bad};}}
        QHeaderView::section {{padding-left:13px;padding-right:13px;border-right:0;font-weight:500;}}
        QTableView {{border:0; border-top:1px solid {border};}}
        QTableView QLineEdit, QTableView QComboBox {{
            border:2px solid {accent}; border-radius:5px; min-height:0; padding:0 9px;
        }}
        QScrollBar:vertical {{width:13px; margin:0; background:{bg};}}
        QScrollBar::handle:vertical {{background:{dim}; min-height:28px;border-radius:3px;margin:3px;}}
        QScrollBar::handle:vertical:hover {{background:{muted};}}
        QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
        QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical {{background:transparent;}}
        """
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--theme", choices=("light", "dark"), default="light")
    parser.add_argument("--compact", action="store_true")
    parser.add_argument(
        "--ribbon",
        nargs="*",
        choices=DEFAULT_RIBBON,
        default=DEFAULT_RIBBON,
        help="Ordered controls to show. Pass --ribbon alone for a table with no ribbon.",
    )
    args = parser.parse_args()
    if len(args.ribbon) != len(set(args.ribbon)):
        parser.error("Each ribbon item can appear only once")
    app = QApplication([sys.argv[0]])
    app.setStyle("Fusion")
    with TemporaryDirectory() as folder:
        demo = WidgetPreview(
            Path(folder), ribbon=args.ribbon, theme=args.theme, compact=args.compact
        )
        demo.show()
        return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
