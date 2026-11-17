"""Paint specialised cells using Qt's item view delegate."""

from functools import lru_cache
from typing import Protocol, cast

from PySide6.QtCore import QAbstractItemModel, QEvent, QObject, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QFocusEvent, QFont, QFontMetrics, QKeyEvent, QPainter, QPalette
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLineEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from .formatters import badge_style, format_value
from .model import DataTableModel, Index
from .proxy import DataTableProxyModel
from .themes import ThemeManager
from .view import TableView


class _ViewItemFields(Protocol):
    """QStyleOptionViewItem fields omitted from the Qt 6.10 typing stubs."""

    state: QStyle.StateFlag
    features: QStyleOptionViewItem.ViewItemFeature
    displayAlignment: Qt.AlignmentFlag
    text: str
    rect: QRect
    palette: QPalette
    widget: QWidget | None
    fontMetrics: QFontMetrics
    direction: Qt.LayoutDirection
    font: QFont


class DataTableDelegate(QStyledItemDelegate):
    edit_feedback = Signal(str)

    def __init__(
        self,
        model: DataTableModel,
        proxy: DataTableProxyModel,
        theme: ThemeManager,
        parent: TableView,
    ) -> None:
        super().__init__(parent)
        self._model = model
        self._proxy = proxy
        self._theme = theme
        self._view = parent

    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: Index) -> QWidget:
        logical_column = index.column()
        column = self._model.columns[logical_column]
        if column.type == "boolean":
            editor = QComboBox(parent)
            editor.addItem("Blank", None)
            editor.addItem("Yes", True)
            editor.addItem("No", False)
            editor.setAccessibleName(column.title or column.key)
            return editor
        line = QLineEdit(parent)
        line.setAccessibleName(column.title or column.key)
        if column.type in ("date", "datetime"):
            line.setPlaceholderText("YYYY-MM-DD" if column.type == "date" else "YYYY-MM-DD HH:MM")
        return line

    def setEditorData(self, editor: QWidget, index: Index) -> None:
        value = index.data(Qt.ItemDataRole.EditRole)
        if isinstance(editor, QComboBox):
            if value is None or isinstance(value, bool):
                editor.setCurrentIndex(1 if value is True else 2 if value is False else 0)
            else:
                editor.addItem(str(value), value)
                editor.setCurrentIndex(editor.count() - 1)
        elif isinstance(editor, QLineEdit):
            editor.setText("" if value is None else str(value))
            editor.selectAll()

    def setModelData(self, editor: QWidget, model: QAbstractItemModel, index: Index) -> None:
        if isinstance(editor, QComboBox):
            value = editor.currentData()
        elif isinstance(editor, QLineEdit):
            value = editor.text()
        else:
            return
        accepted = model.setData(index, value, Qt.ItemDataRole.EditRole)
        editor.setProperty("commitAccepted", accepted)
        message = "" if accepted else self._model.last_edit_error or "Enter a valid value"
        editor.setAccessibleDescription(message)
        self.edit_feedback.emit(message)

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if not isinstance(watched, (QLineEdit, QComboBox)):
            return super().eventFilter(watched, event)
        hints = self.EndEditHint
        if isinstance(event, QKeyEvent) and event.type() == QEvent.Type.KeyPress:
            submission_keys: dict[int, QStyledItemDelegate.EndEditHint] = {
                Qt.Key.Key_Return: hints.SubmitModelCache,
                Qt.Key.Key_Enter: hints.SubmitModelCache,
                Qt.Key.Key_Tab: hints.EditNextItem,
                Qt.Key.Key_Backtab: hints.EditPreviousItem,
            }
            hint = submission_keys.get(event.key())
            if hint is not None:
                self._try_commit(watched, hint)
                return True
        if isinstance(event, QFocusEvent) and event.type() == QEvent.Type.FocusOut:
            focused = QApplication.focusWidget()
            if (
                watched.isVisible()
                and event.reason()
                not in (Qt.FocusReason.PopupFocusReason, Qt.FocusReason.ActiveWindowFocusReason)
                and (focused is None or not watched.isAncestorOf(focused))
            ):
                self._try_commit(watched, hints.NoHint)
            return False
        return super().eventFilter(watched, event)

    def _try_commit(self, editor: QWidget, hint: QStyledItemDelegate.EndEditHint) -> None:
        editor.setProperty("commitAccepted", False)
        self.commitData.emit(editor)
        if editor.property("commitAccepted"):
            self.closeEditor.emit(editor, hint)

    def destroyEditor(self, editor: QWidget, index: Index) -> None:
        self.edit_feedback.emit("")
        super().destroyEditor(editor, index)

    def paint(self, painter: QPainter, option: QStyleOptionViewItem, index: Index) -> None:
        logical_column = index.column()
        column = self._model.columns[logical_column]
        states = QStyle.StateFlag
        selected = bool(cast(_ViewItemFields, option).state & states.State_Selected)
        hovered = self._view.hovered_row == index.row()
        value = self._model.value_at(self._proxy.record_row_at(index), column.key)
        draw_badge = column.type == "badge" and value is not None and value != ""
        style_option = QStyleOptionViewItem(option)
        cell = cast(_ViewItemFields, style_option)
        label = format_value(value, column)
        cell.displayAlignment = self._model.alignment_at(logical_column)
        cell.text = "" if draw_badge else label
        features = QStyleOptionViewItem.ViewItemFeature
        cell.features |= features.HasDisplay
        roles = QPalette.ColorRole
        if selected:
            group = (
                QPalette.ColorGroup.Active
                if cell.state & states.State_Active
                else QPalette.ColorGroup.Inactive
            )
            painter.fillRect(
                cell.rect,
                cell.palette.brush(roles.Highlight)
                if group == QPalette.ColorGroup.Active
                else self._theme.inactive_selection,
            )
            for group in (QPalette.ColorGroup.Active, QPalette.ColorGroup.Inactive):
                cell.palette.setColor(
                    group, roles.Text, cell.palette.color(group, roles.HighlightedText)
                )
        elif hovered:
            painter.fillRect(cell.rect, self._theme.hovered)
        elif cell.features & features.Alternate:
            painter.fillRect(cell.rect, cell.palette.brush(roles.AlternateBase))
        cell.state &= ~(states.State_Selected | states.State_MouseOver)
        cell.features &= ~features.Alternate
        original = cell.rect
        padding = self._theme.cell_padding
        cell.rect = cell.rect.adjusted(padding, 0, -padding, 0)
        if cell.rect.width() <= 0:
            return
        widget = cell.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, style_option, painter, widget)
        if draw_badge:
            colors = badge_style(value, column)
            background = (
                colors.dark_background or colors.background or "#475569"
                if self._theme.dark
                else colors.background or "#e4e9f0"
            )
            self._paint_badge(painter, cell, label, *_badge_colors(background))
        if cell.state & states.State_HasFocus:
            painter.save()
            painter.setPen(self._theme.focus)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(original.adjusted(1, 1, -2, -2))
            painter.restore()

    def _paint_badge(
        self,
        painter: QPainter,
        cell: _ViewItemFields,
        label: str,
        background: QColor,
        foreground: QColor,
    ) -> None:
        available = cell.rect.adjusted(0, 2, 0, -2)
        if available.width() <= 16 or available.height() <= 0:
            return
        text = cell.fontMetrics.elidedText(
            label, Qt.TextElideMode.ElideRight, available.width() - 16
        )
        size = QRect(
            0,
            0,
            cell.fontMetrics.horizontalAdvance(text) + 16,
            min(available.height(), cell.fontMetrics.height() + 6),
        ).size()
        pill = QStyle.alignedRect(cell.direction, cell.displayAlignment, size, available)

        painter.save()
        painter.setClipRect(cell.rect, Qt.ClipOperation.IntersectClip)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(background)
        painter.drawRoundedRect(QRectF(pill), pill.height() / 2, pill.height() / 2)
        painter.setFont(cell.font)
        painter.setPen(foreground)
        painter.drawText(pill, int(Qt.AlignmentFlag.AlignCenter), text)
        painter.restore()


@lru_cache(maxsize=64)
def _badge_colors(color: str) -> tuple[QColor, QColor]:
    background = QColor(color)
    return background, _contrast_text(background)


def _contrast_text(background: QColor) -> QColor:
    """Choose the black or white foreground with the larger WCAG contrast."""
    channels = (background.redF(), background.greenF(), background.blueF())
    linear = [
        value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4
        for value in channels
    ]
    luminance = sum(
        value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722), strict=True)
    )
    return QColor("#000000" if luminance >= 0.179 else "#ffffff")
