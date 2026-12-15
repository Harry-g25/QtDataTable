"""View geometry and hover tracking independent of data and selection."""

from typing import Any

from PySide6.QtCore import QEvent, QRect, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFontMetrics,
    QKeyEvent,
    QMouseEvent,
    QPainter,
    QPalette,
)
from PySide6.QtWidgets import QHeaderView, QStyle, QTableView, QWidget

from .columns import ColumnConfig, ColumnLayout, ColumnLayoutEntry


class _TableHeader(QHeaderView):
    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int) -> None:
        if not rect.isValid():
            return
        painter.save()
        painter.setClipRect(rect, Qt.ClipOperation.IntersectClip)
        palette = self.palette()
        painter.fillRect(rect, palette.color(QPalette.ColorRole.Button))
        model: Any = self.model()
        sorts = model._ordering.sorts if self.isSortIndicatorShown() else ()
        active = dict(sorts)
        index = logicalIndex
        column = model._model.columns[index]
        align = model._model.alignment_at(index)
        inset = self.property("inset") or 10
        rtl = self.isRightToLeft()
        bounds = rect.adjusted(inset, 0, -inset, 0)
        painter.setPen(QColor(self.property("divider")))
        painter.drawLine(rect.bottomLeft(), rect.bottomRight())
        if self.visualIndex(index) < self.count() - 1:
            x = rect.left() if rtl else rect.right()
            painter.drawLine(
                x, rect.top() + rect.height() // 3, x, rect.bottom() - rect.height() // 3
            )
        font = self.font()
        font.setWeight(font.Weight.DemiBold)
        painter.setFont(font)
        metrics = QFontMetrics(font)
        color = (
            QColor(self.property("accent"))
            if index in active
            else palette.color(QPalette.ColorRole.ButtonText)
        )
        painter.setPen(color)
        arrow = ""
        if index in active:
            arrow = ("↑" if active[index] == Qt.SortOrder.AscendingOrder else "↓") + (
                str(list(active).index(index) + 1) if len(active) > 1 else ""
            )
        reserved = metrics.horizontalAdvance(" " + arrow) if arrow else 0
        label = metrics.elidedText(
            column.title or "", Qt.TextElideMode.ElideRight, max(0, bounds.width() - reserved)
        )
        trailing = bool(align & Qt.AlignmentFlag.AlignRight)
        text = (arrow + " " + label if trailing != rtl else label + " " + arrow) if arrow else label
        painter.drawText(bounds, int(QStyle.visualAlignment(self.layoutDirection(), align)), text)
        painter.restore()


class TableView(QTableView):
    action_key = Signal(object)

    def __init__(self, columns: tuple[ColumnConfig, ...], parent: QWidget) -> None:
        super().__init__(parent)
        self._columns = columns
        self._minimums = tuple(column.min_width for column in columns)
        self._stretch: set[int] = set()
        self._widths = [column.width or max(column.min_width, 128) for column in columns]
        self._resizing = False
        self.hovered_row = -1
        self.setHorizontalHeader(_TableHeader(Qt.Orientation.Horizontal, self))
        self.viewport().setMouseTracking(True)
        self.setShowGrid(False)

    def configure_columns(self, *, stretch_columns: bool) -> None:
        self._initial_layout: list[ColumnLayoutEntry] = [
            {
                "key": column.key,
                "width": self._widths[index],
                "visible": column.visible,
                "sizing": "fixed"
                if column.width is not None
                else ("stretch" if stretch_columns or column.stretch else "interactive"),
            }
            for index, column in enumerate(self._columns)
        ]
        self.horizontalHeader().sectionResized.connect(self._section_resized)
        self.reset_column_layout()

    def reset_column_layout(self) -> None:
        self.restore_column_layout(self._initial_layout)

    def _section_resized(self, index: int, previous: int, width: int) -> None:
        if not width:
            return
        self._widths[index] = width
        if self._resizing:
            return
        if width < self._minimums[index]:
            self.horizontalHeader().resizeSection(index, self._minimums[index])
        self._resize_stretched()

    def _resize_stretched(self) -> None:
        if self._resizing or not self._stretch:
            return
        header = self.horizontalHeader()
        visible = [
            index for index in range(len(self._minimums)) if not header.isSectionHidden(index)
        ]
        stretched = [index for index in visible if index in self._stretch]
        if not stretched:
            return
        occupied = sum(
            self._minimums[index] if index in self._stretch else header.sectionSize(index)
            for index in visible
        )
        extra, remainder = divmod(max(0, self.viewport().width() - occupied), len(stretched))
        self._resizing = True
        try:
            for position, index in enumerate(stretched):
                width = self._minimums[index] + extra + (position < remainder)
                header.resizeSection(index, width)
        finally:
            self._resizing = False

    def apply_visibility(self, index: int, *, visible: bool) -> None:
        self.setColumnHidden(index, not visible)
        self._resize_stretched()

    def column_width(self, index: int) -> int:
        return self._widths[index]

    def is_stretched(self, index: int) -> bool:
        return index in self._stretch

    def set_stretch(self, enabled: bool, *, index: int | None = None) -> None:
        header = self.horizontalHeader()
        modes = QHeaderView.ResizeMode
        for i in range(header.count()) if index is None else (index,):
            if enabled and (index is not None or header.sectionResizeMode(i) == modes.Interactive):
                self._stretch.add(i)
                header.setSectionResizeMode(i, modes.Fixed)
            elif not enabled and i in self._stretch:
                self._stretch.remove(i)
                header.setSectionResizeMode(i, modes.Interactive)
        self._resize_stretched()

    def set_fixed_width(self, index: int, width: int) -> None:
        self._stretch.discard(index)
        self._widths[index] = width
        header = self.horizontalHeader()
        header.setSectionResizeMode(index, QHeaderView.ResizeMode.Fixed)
        header.resizeSection(index, width)
        self._resize_stretched()

    def column_layout(self) -> ColumnLayout:
        header = self.horizontalHeader()
        entries: list[ColumnLayoutEntry] = []
        for visual in range(header.count()):
            index = header.logicalIndex(visual)
            entries.append(
                {
                    "key": self._columns[index].key,
                    "width": self._widths[index],
                    "visible": not header.isSectionHidden(index),
                    "sizing": "stretch"
                    if index in self._stretch
                    else (
                        "fixed"
                        if header.sectionResizeMode(index) == QHeaderView.ResizeMode.Fixed
                        else "interactive"
                    ),
                }
            )
        return {"version": 1, "columns": entries}

    def restore_column_layout(self, entries: list[ColumnLayoutEntry]) -> None:
        indexes = {column.key: index for index, column in enumerate(self._columns)}
        header = self.horizontalHeader()
        self._resizing = True
        try:
            for visual, entry in enumerate(entries):
                index = indexes[entry["key"]]
                header.moveSection(header.visualIndex(index), visual)
                sizing = entry["sizing"]
                if sizing == "stretch":
                    self._stretch.add(index)
                else:
                    self._stretch.discard(index)
                mode = (
                    QHeaderView.ResizeMode.Interactive
                    if sizing == "interactive"
                    else QHeaderView.ResizeMode.Fixed
                )
                header.setSectionResizeMode(index, mode)
                width = max(self._minimums[index], entry["width"])
                header.resizeSection(index, width)
                self._widths[index] = width
                self.setColumnHidden(index, not entry["visible"])
        finally:
            self._resizing = False
        self._resize_stretched()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        index = self.currentIndex()
        if (
            index.isValid()
            and not event.modifiers()
            and self._columns[index.column()].presentation in ("button", "link", "icon")
            and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space)
        ):
            self.action_key.emit(index)
            return
        if index.isValid() and not event.modifiers() and index.flags() & Qt.ItemFlag.ItemIsEditable:
            if event.key() in (Qt.Key.Key_F2, Qt.Key.Key_Return, Qt.Key.Key_Enter):
                self.edit(index)
                return
            if (
                event.key() == Qt.Key.Key_Space
                and self._columns[index.column()].presentation == "checkbox"
            ):
                self.model().setData(index, not index.data(Qt.ItemDataRole.EditRole))
                return
        super().keyPressEvent(event)

    def viewportEvent(self, event: QEvent) -> bool:
        if event.type() == QEvent.Type.MouseMove and isinstance(event, QMouseEvent):
            self._set_hovered_row(self.indexAt(event.position().toPoint()).row())
        elif event.type() == QEvent.Type.Leave:
            self._set_hovered_row(-1)
        result = super().viewportEvent(event)
        if event.type() == QEvent.Type.Resize and hasattr(self, "_stretch"):
            self._resize_stretched()
        return result

    def scrollContentsBy(self, dx: int, dy: int) -> None:
        self._set_hovered_row(-1)
        super().scrollContentsBy(dx, dy)

    def _set_hovered_row(self, row: int) -> None:
        if row != self.hovered_row:
            previous = self.hovered_row
            self.hovered_row = row
            viewport = self.viewport()
            for affected in (previous, row):
                if 0 <= affected < self.model().rowCount():
                    bounds = QRect(
                        0,
                        self.rowViewportPosition(affected),
                        viewport.width(),
                        self.rowHeight(affected),
                    )
                    viewport.update(bounds.intersected(viewport.rect()))
