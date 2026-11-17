"""View geometry and hover tracking independent of data and selection."""

from typing import Protocol, cast

from PySide6.QtCore import QEvent, QPointF, QRect, Qt
from PySide6.QtGui import QMouseEvent, QPainter, QPalette, QPen, QPolygonF
from PySide6.QtWidgets import QHeaderView, QStyle, QStyleOptionHeader, QTableView, QWidget

from .columns import ColumnConfig, ColumnLayout, ColumnLayoutEntry


class _HeaderFields(Protocol):
    """QStyleOptionHeader fields omitted from the Qt 6.10 typing stubs."""

    rect: QRect
    sortIndicator: QStyleOptionHeader.SortIndicator


class _TableHeader(QHeaderView):
    def paintSection(self, painter: QPainter, rect: QRect, logicalIndex: int) -> None:
        if not self.isSortIndicatorShown() or self.sortIndicatorSection() != logicalIndex:
            super().paintSection(painter, rect, logicalIndex)
            return

        option = QStyleOptionHeader()
        self.initStyleOption(option)
        self.initStyleOptionForIndex(option, logicalIndex)
        fields = cast(_HeaderFields, option)
        fields.rect = rect
        fields.sortIndicator = QStyleOptionHeader.SortIndicator.None_
        painter.save()
        self.style().drawControl(QStyle.ControlElement.CE_Header, option, painter, self)
        if rect.width() >= 24:
            rtl = self.layoutDirection() == Qt.LayoutDirection.RightToLeft
            x = rect.left() + 10 if rtl else rect.right() - 10
            y = rect.center().y()
            step = 2.5 if self.sortIndicatorOrder() == Qt.SortOrder.AscendingOrder else -2.5
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            pen = QPen(self.palette().color(QPalette.ColorRole.ButtonText), 1.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(pen)
            painter.drawPolyline(
                QPolygonF(
                    [
                        QPointF(x - 4, y + step),
                        QPointF(x, y - step),
                        QPointF(x + 4, y + step),
                    ]
                )
            )
        painter.restore()


class TableView(QTableView):
    def __init__(self, columns: tuple[ColumnConfig, ...], parent: QWidget) -> None:
        super().__init__(parent)
        self._columns = columns
        self._minimums = tuple(column.min_width for column in columns)
        self._stretch = {index for index, column in enumerate(columns) if column.stretch}
        self._widths = [column.width or max(column.min_width, 128) for column in columns]
        self._resizing = False
        self.hovered_row = -1
        self.setHorizontalHeader(_TableHeader(Qt.Orientation.Horizontal, self))
        self.viewport().setMouseTracking(True)
        self.setShowGrid(False)

    def configure_columns(self, columns: tuple[ColumnConfig, ...]) -> None:
        header = self.horizontalHeader()
        header.setMinimumSectionSize(1)
        for index, column in enumerate(columns):
            mode = QHeaderView.ResizeMode.Interactive
            if column.width is not None or column.stretch:
                mode = QHeaderView.ResizeMode.Fixed
            header.setSectionResizeMode(index, mode)
            header.resizeSection(index, self._widths[index])
            self.setColumnHidden(index, not column.visible)
        header.sectionResized.connect(self._section_resized)
        self._resize_stretched()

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
