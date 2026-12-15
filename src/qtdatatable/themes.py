"""Built-in light and dark palettes for the data table."""

from dataclasses import dataclass
from typing import Literal, TypeAlias

from PySide6.QtCore import QObject, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QGuiApplication, QPalette
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit, QPushButton, QTableView, QWidget

ThemeName: TypeAlias = Literal["auto", "light", "dark", "system"]
_COLOR_FIELDS = (
    "background",
    "text",
    "header_background",
    "header_text",
    "border",
    "selected",
    "selected_text",
    "hovered",
    "alternate",
)


@dataclass(frozen=True, slots=True)
class ThemeConfig:
    """Override a built-in theme with colours, a font or a row height."""

    mode: ThemeName = "auto"
    background: str | None = None
    text: str | None = None
    header_background: str | None = None
    header_text: str | None = None
    border: str | None = None
    selected: str | None = None
    selected_text: str | None = None
    hovered: str | None = None
    alternate: str | None = None
    font_family: str | None = None
    font_size: int | None = None
    row_height: int | None = None
    density: Literal["compact", "normal", "comfortable"] = "normal"
    cell_padding: int = 7
    header_padding: int = 6
    control_height: int | None = None
    focus: str | None = None
    disabled_text: str | None = None
    error_text: str | None = None
    inactive_selected: str | None = None
    separators: bool = True
    status_text: str | None = None

    def __post_init__(self) -> None:
        if type(self.separators) is not bool:
            raise TypeError("separators must be a bool")
        if self.mode not in ("light", "dark", "auto", "system"):
            raise ValueError("theme must be 'auto', 'light', 'dark' or 'system'")
        if self.density not in ("compact", "normal", "comfortable"):
            raise ValueError("density must be 'compact', 'normal' or 'comfortable'")
        for field in (
            *_COLOR_FIELDS,
            "status_text",
            "focus",
            "disabled_text",
            "error_text",
            "inactive_selected",
        ):
            color = getattr(self, field)
            if color is not None:
                if not isinstance(color, str) or not QColor.isValidColorName(color):
                    raise ValueError(f"Invalid theme colour for {field}: {color!r}")
                parsed = QColor(color)
                if parsed.alpha() != 255:
                    raise ValueError(f"Theme colour for {field} must be opaque")
                object.__setattr__(self, field, parsed.name())
        for field in ("font_size", "row_height", "control_height"):
            size = getattr(self, field)
            if size is not None and (type(size) is not int or size < 1):
                raise ValueError(f"{field} must be a positive integer")
        for field in ("cell_padding", "header_padding"):
            size = getattr(self, field)
            if type(size) is not int or size < 0:
                raise ValueError(f"{field} must be a non-negative integer")
        if self.font_family is not None and (
            not isinstance(self.font_family, str) or not self.font_family.strip()
        ):
            raise ValueError("font_family must be a non-blank string")


@dataclass(frozen=True, slots=True)
class _Colors:
    background: str
    text: str
    header_background: str
    header_text: str
    border: str
    selected: str
    selected_text: str
    hovered: str
    alternate: str


_LIGHT = _Colors(
    "#ffffff",
    "#18283f",
    "#f1f5fa",
    "#253955",
    "#d8e1eb",
    "#d6e7ff",
    "#18283f",
    "#edf4fe",
    "#f8fafd",
)
_DARK = _Colors(
    "#1c2533",
    "#ebf1f9",
    "#253246",
    "#e5edf8",
    "#3c4b60",
    "#294d77",
    "#ebf1f9",
    "#283951",
    "#212d3e",
)
_DENSITY_HEIGHTS = {"compact": 28, "normal": 36, "comfortable": 44}


class ThemeManager(QObject):
    def __init__(
        self,
        host: QWidget,
        view: QTableView,
        theme: ThemeName | ThemeConfig,
        row_height: int | None,
    ) -> None:
        super().__init__(host)
        self._host = host
        self._host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._view = view
        self._row_height = row_height
        self.dark = False
        self.hovered = QColor()
        self.focus = QColor()
        self.inactive_selection = QColor()
        self.set_theme(theme)
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._apply)

    def set_theme(self, theme: ThemeName | ThemeConfig) -> None:
        self._theme = theme if isinstance(theme, ThemeConfig) else ThemeConfig(mode=theme)
        self._apply()

    def _apply(self) -> None:
        mode = self._theme.mode
        scheme = QGuiApplication.styleHints().colorScheme()
        system_dark = scheme == Qt.ColorScheme.Dark
        if scheme == Qt.ColorScheme.Unknown:
            system_dark = QApplication.palette().color(QPalette.ColorRole.Window).lightness() < 128
        self.dark = mode == "dark" or (mode in ("auto", "system") and system_dark)
        base = _DARK if self.dark else _LIGHT
        roles = QPalette.ColorRole
        app_palette = QApplication.palette()
        if mode == "system":
            base = _Colors(
                *(
                    app_palette.color(role).name()
                    for role in (
                        roles.Base,
                        roles.Text,
                        roles.Button,
                        roles.ButtonText,
                        roles.Mid,
                        roles.Highlight,
                        roles.HighlightedText,
                        roles.AlternateBase,
                        roles.AlternateBase,
                    )
                )
            )
        colors = _Colors(
            *(getattr(self._theme, key) or getattr(base, key) for key in _COLOR_FIELDS)
        )
        self.hovered = QColor(colors.hovered)
        self.separators = self._theme.separators
        self.border = QColor(colors.border)
        focus = self._theme.focus or (
            colors.header_text if mode == "system" else "#90baff" if self.dark else "#245bce"
        )
        self.focus = QColor(focus)
        inactive = self._theme.inactive_selected
        if inactive is None and mode == "system":
            inactive = app_palette.color(QPalette.ColorGroup.Inactive, roles.Highlight).name()
        self.inactive_selection = QColor(inactive or colors.selected)
        disabled = self._theme.disabled_text or (
            app_palette.color(QPalette.ColorGroup.Disabled, roles.ButtonText).name()
            if mode == "system"
            else "#9facbd"
            if self.dark
            else "#5c6b7c"
        )
        error = self._theme.error_text or (
            colors.text if mode == "system" else ("#ffb4bc" if self.dark else "#a42737")
        )
        self.error = QColor(error)
        self.cell_padding = self._theme.cell_padding
        self._view.horizontalHeader().setProperty("inset", self.cell_padding + 3)
        self._view.horizontalHeader().setProperty("accent", focus)
        self._view.horizontalHeader().setProperty("divider", colors.border)
        status = self._theme.status_text or colors.text
        pad = {"compact": 4, "normal": 6, "comfortable": 8}[self._theme.density]
        primary = colors.selected if mode == "system" else "#94bfff" if self.dark else "#245bce"
        on_primary = (
            colors.selected_text if mode == "system" else "#11213c" if self.dark else "#ffffff"
        )
        header_padding = self._theme.header_padding
        control_height = (
            self._theme.control_height
            or {"compact": 22, "normal": 24, "comfortable": 26}[self._theme.density]
        )
        parent = self._host.parentWidget()
        font = QFont(parent.font() if parent is not None else QApplication.font())
        if self._theme.font_family is not None:
            font.setFamily(self._theme.font_family)
        if self._theme.font_size is not None:
            font.setPointSize(self._theme.font_size)
        digits = QFont.Tag.fromString("tnum")
        if digits is not None:
            font.setFeature(digits, 1)
        self._host.setFont(font)
        # Set the header font before polishing section styles, which cache its metrics.
        for widget in self._host.findChildren(QWidget):
            if widget in (
                self._view,
                self._view.viewport(),
                self._view.horizontalHeader(),
                self._view.verticalHeader(),
            ) or isinstance(widget, (QLineEdit, QComboBox, QPushButton)):
                widget.setFont(font)
        row_height = (
            self._theme.row_height
            or self._row_height
            or max(
                _DENSITY_HEIGHTS[self._theme.density], QFontMetrics(font, self._view).height() + 8
            )
        )
        self._view.verticalHeader().setDefaultSectionSize(row_height)
        palette = self._host.palette()
        for role, color in (
            (roles.Base, colors.background),
            (roles.Window, colors.background),
            (roles.Button, colors.header_background),
            (roles.Text, colors.text),
            (roles.WindowText, colors.text),
            (roles.ButtonText, colors.header_text),
            (roles.Highlight, colors.selected),
            (roles.HighlightedText, colors.selected_text),
            (roles.AlternateBase, colors.alternate),
        ):
            palette.setColor(role, QColor(color))
        palette.setColor(QPalette.ColorGroup.Inactive, roles.Highlight, self.inactive_selection)
        if mode == "system" and self._theme.selected_text is None:
            palette.setColor(
                QPalette.ColorGroup.Inactive,
                roles.HighlightedText,
                app_palette.color(QPalette.ColorGroup.Inactive, roles.HighlightedText),
            )
        self._host.setPalette(palette)
        self._host.setStyleSheet(
            f"""
            DataTable {{ background: {colors.background}; }}
            QTableView {{
                border: 1px solid {colors.border};
                background: {colors.background};
                color: {colors.text};
                alternate-background-color: {colors.alternate};
                selection-background-color: {colors.selected};
                selection-color: {colors.selected_text};
            }}
            QTableView#frozen {{border:none;}}
            QWidget#loadingOverlay {{background:{colors.header_background}; border:1px solid {colors.border}; border-radius:8px;}}
            QHeaderView::section {{
                background: {colors.header_background};
                color: {colors.header_text};
                padding: {header_padding}px {self.cell_padding + 3}px;
                border: 0;
                border-right: 1px solid {colors.border};
                border-bottom: 1px solid {colors.border};
            }}
            QTableCornerButton::section {{
                background: {colors.header_background};
                border: 1px solid {colors.border};
            }}
            QLabel {{color: {colors.text}; background:transparent;}}
            QLabel#findHint {{background:{colors.alternate};color:{disabled};padding:0 4px;border:1px solid {colors.border};border-radius:4px;}}
            QWidget#footer {{background:{colors.header_background};}}
            QWidget#footer QLabel {{color:{status};}}
            QWidget#footer QLabel#selectedCount {{color:{focus}; font-weight:600;}}
            QLineEdit {{
                color:{colors.text}; background:{colors.background};
                border:1px solid {colors.border}; border-radius:6px;
                padding:{pad}px 8px; min-height:{control_height}px;
            }}
            QComboBox {{
                background:{colors.background}; color:{colors.text}; border:1px solid {colors.border};
                padding:{pad}px 22px {pad}px 9px; border-radius:6px; min-height:{control_height}px;
            }}
            QComboBox::drop-down {{border:0; width:22px;}}
            QComboBox::down-arrow {{image:none;}}
            QComboBox QAbstractItemView, QMenu {{
                color:{colors.text}; background:{colors.background}; border:1px solid {colors.border};
                selection-background-color:{colors.hovered}; selection-color:{colors.text}; padding:4px;
            }}
            QComboBox QAbstractItemView::item {{padding:{pad + 2}px 6px;}}
            QMenu::item {{padding:{pad + 2}px 26px;}}
            QMenu::item:selected {{background:{colors.hovered};}}
            QMenu::separator {{height:1px; background:{colors.border}; margin:4px 6px;}}
            QPushButton {{
                background:{colors.background}; color:{colors.text}; border:1px solid {colors.border};
                border-radius:6px; padding:{pad}px 10px; min-height:{control_height}px; font-weight:500;
            }}
            QPushButton#quiet {{background: transparent; border:1px solid transparent;}}
            QLineEdit:hover,QComboBox:hover,QPushButton:hover,QPushButton#quiet:hover {{background:{colors.hovered};}}
            QLineEdit:focus,QComboBox:focus,QPushButton:focus,QPushButton#quiet:focus {{border-color:{focus};}}
            QComboBox:on,QPushButton:pressed,QPushButton:checked {{background:{colors.selected};color:{colors.selected_text};border-color:{focus};}}
            QPushButton#primary {{background:{primary};color:{on_primary};border-color:{primary};}}
            QPushButton#primary:hover {{border-color:{colors.text};}}
            QPushButton#primary:pressed,QPushButton#primary:focus {{border:2px solid {colors.text};padding:{pad - 1}px 9px;}}
            QTableView QLineEdit,QTableView QComboBox,QTableView QPlainTextEdit {{
                min-height:0px; padding:0px {self.cell_padding}px; color:{colors.text};
                background:{colors.background}; border:2px solid {focus}; border-radius:4px;
            }}
            QTableView QComboBox {{padding-right:22px;}}
            QLabel[error="true"],QWidget#footer QLabel[error="true"] {{color:{error};}}
            QPushButton:disabled,QPushButton#quiet:disabled,QComboBox:disabled,QLineEdit:disabled,
            QLabel:disabled,QMenu::item:disabled,QWidget#footer QLabel:disabled,QWidget#footer QLabel#selectedCount:disabled {{
                color:{disabled};background:{colors.alternate};
            }}
            QScrollBar:vertical {{background:transparent;width:14px;}}
            QScrollBar:horizontal {{background:transparent;height:14px;}}
            QScrollBar::handle:vertical {{background:{disabled}; border-radius:3px; margin:2px 4px; min-height:28px;}}
            QScrollBar::handle:horizontal {{background:{disabled};border-radius:3px;margin:4px 2px;min-width:28px;}}
            QScrollBar::handle:hover {{background:{focus};}}
            QScrollBar::handle:pressed {{background:{colors.text};}}
            QScrollBar::add-line,QScrollBar::sub-line {{width:0px;height:0px;}}
            QScrollBar::add-page,QScrollBar::sub-page {{background:transparent;}}
            """
        )
        self._view.setPalette(palette)
        self._view.viewport().setPalette(palette)
        self._view.horizontalHeader().setPalette(palette)
        self._view.viewport().update()
