"""Paint specialised cells using Qt's item view delegate."""

from functools import lru_cache
from typing import Any, Protocol, cast

from PySide6.QtCore import QAbstractItemModel, QEvent, QObject, QRect, QRectF, Qt, Signal
from PySide6.QtGui import (
    QColor,
    QFocusEvent,
    QFont,
    QFontMetrics,
    QKeyEvent,
    QPainter,
    QPalette,
    QPixmap,
)
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QLineEdit,
    QPlainTextEdit,
    QStyle,
    QStyledItemDelegate,
    QStyleOptionViewItem,
    QWidget,
)

from .columns import Rule
from .controls import ChoiceBox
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
        self.row_style: Rule | None = None

    def createEditor(self, parent: QWidget, option: QStyleOptionViewItem, index: Index) -> QWidget:
        logical_column = index.column()
        column = self._model.columns[logical_column]
        if column.presentation == "multiline":
            area = QPlainTextEdit(parent)
            area.setAccessibleName(column.title or column.key)
            return area
        if column.type == "boolean" or column.choices:
            editor = ChoiceBox(parent)
            editor.addItem("Blank", None)
            for key, label in (
                column.choices or {True: self.tr("Yes"), False: self.tr("No")}
            ).items():
                editor.addItem(label, key)
            editor.setAccessibleName(column.title or column.key)
            return editor
        line = QLineEdit(parent)
        line.setAlignment(self._model.alignment_at(logical_column))
        line.setAccessibleName(column.title or column.key)
        if column.type in ("date", "datetime"):
            line.setPlaceholderText("YYYY-MM-DD" if column.type == "date" else "YYYY-MM-DD HH:MM")
        return line

    def setEditorData(self, editor: QWidget, index: Index) -> None:
        value = index.data(Qt.ItemDataRole.EditRole)
        if isinstance(editor, QPlainTextEdit):
            editor.setPlainText(str(value or ""))
        elif isinstance(editor, QComboBox):
            raw = self._model.value_at(
                self._proxy.record_row_at(index), self._model.columns[index.column()].key
            )
            for i in range(editor.count()):
                if editor.itemData(i) == raw and type(editor.itemData(i)) is type(raw):
                    editor.setCurrentIndex(i)
                    break
            else:
                editor.addItem(str(raw), raw)
                editor.setCurrentIndex(editor.count() - 1)
        elif isinstance(editor, QLineEdit):
            editor.setText("" if value is None else str(value))
            editor.selectAll()

    def setModelData(self, editor: QWidget, model: QAbstractItemModel, index: Index) -> None:
        if isinstance(editor, QComboBox):
            value = editor.currentData()
        elif isinstance(editor, QPlainTextEdit):
            value = editor.toPlainText()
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
        if not isinstance(watched, (QLineEdit, QComboBox, QPlainTextEdit)):
            return super().eventFilter(watched, event)
        hints = self.EndEditHint
        if isinstance(event, QKeyEvent) and event.type() == QEvent.Type.KeyPress:
            if (
                isinstance(watched, QPlainTextEdit)
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and not event.modifiers()
            ):
                return False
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
        row = self._proxy.record_row_at(index)
        value = self._model.value_at(row, column.key)
        kind = column.presentation
        draw_badge = column.type == "badge" and value is not None and value != ""
        style_option = QStyleOptionViewItem(option)
        cell = cast(_ViewItemFields, style_option)
        label = format_value(value, column)
        cell.displayAlignment = self._model.alignment_at(logical_column)
        if kind == "checkbox":
            label = ("☑ " if value else "☐ ") + label
        if kind == "tags":
            label = "  ·  ".join(t.strip() for t in label.split(","))
        cell.text = "" if draw_badge or kind in ("thumbnail", "button", "multiline") else label
        features = QStyleOptionViewItem.ViewItemFeature
        cell.features |= features.HasDisplay
        roles = QPalette.ColorRole
        conditional = None
        if column.style or self.row_style:
            snapshot = self._model.snapshot(row)
            if column.style:
                conditional = column.style(snapshot)
            if conditional is None and self.row_style:
                conditional = self.row_style(snapshot)
        if column.primary or (conditional and conditional.bold) or kind == "link":
            font = QFont(cell.font)
            if kind == "link":
                font.setUnderline(True)
            else:
                font.setWeight(QFont.Weight.DemiBold)
            cell.font = font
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
        elif conditional and conditional.background:
            painter.fillRect(cell.rect, QColor(conditional.background))
        elif cell.features & features.Alternate:
            painter.fillRect(cell.rect, cell.palette.brush(roles.AlternateBase))
        if not selected:
            if conditional and conditional.foreground and not hovered:
                cell.palette.setColor(roles.Text, QColor(conditional.foreground))
            elif kind == "link":
                cell.palette.setColor(roles.Text, self._theme.focus)
            elif column.key == self._model.row_key and not column.primary:
                cell.palette.setColor(roles.Text, cell.palette.color(roles.ButtonText))
        cell.state &= ~(states.State_Selected | states.State_MouseOver)
        cell.features &= ~features.Alternate
        original = QRect(cell.rect)
        if self._theme.separators:
            painter.fillRect(
                original.left(), original.bottom(), original.width(), 1, self._theme.border
            )
        if selected and self._view.horizontalHeader().sectionPosition(logical_column) == 0:
            painter.fillRect(
                original.right() - 2 if self._view.isRightToLeft() else original.left(),
                original.top(),
                3,
                original.height(),
                self._theme.focus,
            )
        if self._model.modified(row, column.key):
            painter.fillRect(original.right() - 5, original.top() + 2, 4, 4, self._theme.focus)
        if self._model.errors and self._model.stored_id(row) in self._model.errors:
            painter.fillRect(
                original.left(), original.bottom() - 1, original.width(), 2, self._theme.error
            )
        padding = self._theme.cell_padding
        cell.rect = cell.rect.adjusted(padding, 0, -padding, 0)
        if cell.rect.width() <= 0:
            return
        widget = cell.widget
        style = widget.style() if widget is not None else QApplication.style()
        style.drawControl(QStyle.ControlElement.CE_ItemViewItem, style_option, painter, widget)
        if kind == "progress" and value is not None:
            self._progress(painter, cell, value, label, column.percentage_input == "points")
        if kind == "thumbnail" and isinstance(value, str) and value:
            pixmap = QPixmap(value)
            if not pixmap.isNull():
                scaled = pixmap.scaled(
                    cell.rect.size(),
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
                painter.drawPixmap(cell.rect.topLeft(), scaled)
        if kind in ("button", "multiline"):
            painter.save()
            painter.setPen(cell.palette.color(roles.Text))
            painter.setFont(cell.font)
            if kind == "button":
                painter.setRenderHint(QPainter.RenderHint.Antialiasing)
                painter.drawRoundedRect(cell.rect.adjusted(1, 4, -1, -4), 5, 5)
                painter.drawText(cell.rect, int(Qt.AlignmentFlag.AlignCenter), label)
            else:
                painter.drawText(
                    cell.rect, int(cell.displayAlignment) | int(Qt.TextFlag.TextWordWrap), label
                )
            painter.restore()
        if draw_badge:
            colors = badge_style(value, column)
            background = (
                colors.dark_background or colors.background or "#475569"
                if self._theme.dark
                else colors.background or "#e4e9f0"
            )
            foreground = colors.dark_foreground if self._theme.dark else colors.foreground
            self._paint_badge(painter, cell, label, *_badge_colors(background, foreground))
        if cell.state & states.State_HasFocus:
            painter.save()
            painter.setPen(self._theme.focus)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(original.adjusted(1, 1, -2, -2))
            painter.restore()

    def _progress(
        self, painter: QPainter, cell: _ViewItemFields, value: Any, label: str, points: bool
    ) -> None:
        try:
            fraction = max(0.0, min(1.0, float(value) / (100 if points else 1)))
        except (ValueError, TypeError, OverflowError):
            return
        width = (
            cell.rect.width()
            - max(
                cell.fontMetrics.horizontalAdvance("100%"),
                cell.fontMetrics.horizontalAdvance(label),
            )
            - 16
        )
        if width < 16:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        track = QRectF(cell.rect.left() + 3, cell.rect.center().y() - 2.5, width, 5)
        if cell.direction == Qt.LayoutDirection.RightToLeft:
            track.moveRight(cell.rect.right() - 3)
        painter.setBrush(self._theme.border)
        painter.drawRoundedRect(track, 2.5, 2.5)
        track.setWidth(width * fraction)
        painter.setBrush(self._theme.focus)
        painter.drawRoundedRect(track, 2.5, 2.5)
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
def _badge_colors(color: str, foreground: str | None = None) -> tuple[QColor, QColor]:
    background = QColor(color)
    return background, QColor(foreground) if foreground else _contrast_text(background)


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
