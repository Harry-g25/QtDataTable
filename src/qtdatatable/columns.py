"""Column definitions accepted by DataTable."""

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Literal, TypeAlias, TypedDict

from PySide6.QtGui import QColor

ColumnType: TypeAlias = Literal[
    "text", "integer", "number", "currency", "percentage", "date", "datetime", "boolean", "badge"
]
Alignment: TypeAlias = Literal["left", "center", "right"]
NUMERIC_TYPES = frozenset({"integer", "number", "currency", "percentage"})


@dataclass(frozen=True, slots=True)
class BadgeStyle:
    """Override a badge's display label and its light and dark background colours."""

    label: str | None = None
    background: str | None = None
    dark_background: str | None = None

    def __post_init__(self) -> None:
        if self.label is not None and not isinstance(self.label, str):
            raise TypeError("Badge label must be a string")
        for color in (self.background, self.dark_background):
            if color is not None and (
                not isinstance(color, str)
                or not QColor.isValidColorName(color)
                or QColor(color).alpha() != 255
            ):
                raise ValueError(f"Invalid opaque badge colour: {color!r}")


@dataclass(frozen=True, slots=True)
class ColumnConfig:
    """Describe a column by stable key, heading, type and presentation options."""

    key: str
    title: str | None = None
    type: ColumnType = "text"
    width: int | None = None
    min_width: int = 48
    stretch: bool = False
    alignment: Alignment | None = None
    sortable: bool = True
    filterable: bool = True
    editable: bool | None = None
    visible: bool = True
    format: str | None = None
    searchable: bool = True
    currency_symbol: str = "£"
    percentage_input: Literal["fraction", "points"] = "fraction"
    badges: Mapping[str, BadgeStyle | Mapping[str, str | None]] = field(default_factory=dict)
    validator: Callable[[Any], str | None] | None = None
    formatter: Callable[[Any], str] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.key, str) or not self.key.strip():
            raise ValueError("Column keys must be non-blank strings")
        if self.title is None:
            object.__setattr__(self, "title", self.key)
        elif not isinstance(self.title, str):
            raise TypeError(f"{self.key}: title must be a string")
        if self.type not in (
            "text",
            "integer",
            "number",
            "currency",
            "percentage",
            "date",
            "datetime",
            "boolean",
            "badge",
        ):
            raise ValueError(f"{self.key}: unknown column type {self.type!r}")
        if self.alignment not in (None, "left", "center", "right"):
            raise ValueError(f"{self.key}: alignment must be left, center or right")
        if type(self.min_width) is not int or self.min_width < 1:
            raise ValueError(f"{self.key}: min_width must be a positive integer")
        if self.width is not None and (type(self.width) is not int or self.width < self.min_width):
            raise ValueError(f"{self.key}: width must be at least min_width")
        if self.width is not None and self.stretch:
            raise ValueError(f"{self.key}: choose either a fixed width or stretch")
        if self.format is not None and not isinstance(self.format, str):
            raise TypeError(f"{self.key}: format must be a string")
        for name in ("stretch", "sortable", "filterable", "visible", "searchable"):
            if type(getattr(self, name)) is not bool:
                raise TypeError(f"{self.key}: {name} must be a bool")
        if self.editable is not None and type(self.editable) is not bool:
            raise TypeError(f"{self.key}: editable must be True, False or None")
        if not isinstance(self.currency_symbol, str):
            raise TypeError(f"{self.key}: currency_symbol must be a string")
        if self.percentage_input not in ("fraction", "points"):
            raise ValueError(f"{self.key}: percentage_input must be 'fraction' or 'points'")
        if not isinstance(self.badges, Mapping):
            raise TypeError(f"{self.key}: badges must be a mapping")
        if self.validator is not None and not callable(self.validator):
            raise TypeError(f"{self.key}: validator must be callable")
        if self.formatter is not None:
            if not callable(self.formatter):
                raise TypeError(f"{self.key}: formatter must be callable")
            if self.format is not None:
                raise ValueError(f"{self.key}: choose a format or a formatter")
        normalized = {}
        for value, style in self.badges.items():
            if not isinstance(value, str):
                raise TypeError(f"{self.key}: badge values must be strings")
            if isinstance(style, Mapping):
                style = BadgeStyle(**style)
            if not isinstance(style, BadgeStyle):
                raise TypeError(f"{self.key}: badge styles must be a mapping or BadgeStyle")
            if value.casefold() in normalized:
                raise ValueError(f"{self.key}: duplicate badge value {value!r}")
            normalized[value.casefold()] = style
        object.__setattr__(self, "badges", MappingProxyType(normalized))


def TableColumn(
    key: str,
    title: str | None = None,
    width: int | None = None,
    align: Alignment | None = None,
    **options: Any,
) -> ColumnConfig:
    """Create a ColumnConfig with the familiar CTkDataTable constructor spelling.

    Accepts ColumnConfig options and the align, date_format, datetime_format,
    and badge_colors aliases. Use QtDataTable's types and formatter signatures.
    """
    if align is not None:
        if "alignment" in options:
            raise TypeError(f"{key}: supply only one of 'align' and 'alignment'")
        options["align"] = align
    return _column_from_mapping(dict(options, key=key, title=title, width=width))


class Column(Mapping[str, Any]):
    """Build a column by chaining methods, then pass it in DataTable(columns=...)."""

    def __init__(self, key: str) -> None:
        self._options: dict[str, Any] = {"key": key}

    def __getitem__(self, key: str) -> Any:
        return self._options[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._options)

    def __len__(self) -> int:
        return len(self._options)

    def title(self, title: str) -> "Column":
        """Set the heading."""
        self._options["title"] = title
        return self

    def width(self, pixels: int) -> "Column":
        """Set a fixed width in logical pixels."""
        self._options["width"] = pixels
        return self

    def min_width(self, pixels: int) -> "Column":
        """Set the minimum width for stretching and manual resizing."""
        self._options["min_width"] = pixels
        return self

    def stretch(self) -> "Column":
        """Share spare viewport width with other stretched columns."""
        self._options["stretch"] = True
        return self

    def align(self, align: Alignment) -> "Column":
        """Align cells left, center or right."""
        self._options["align"] = align
        return self

    def hide(self) -> "Column":
        """Hide the column initially."""
        self._options["visible"] = False
        return self

    def no_sort(self) -> "Column":
        """Disable sorting on the column."""
        self._options["sortable"] = False
        return self

    def no_search(self) -> "Column":
        """Exclude the column from global search."""
        self._options["searchable"] = False
        return self

    def no_filter(self) -> "Column":
        """Disable column filters for this field."""
        self._options["filterable"] = False
        return self

    def editable(self, enabled: bool = True) -> "Column":
        """Override the table's default editing policy for this column."""
        self._options["editable"] = enabled
        return self

    def validate(self, func: Callable[[Any], str | None]) -> "Column":
        """Check parsed editor input. Return an error message or None to accept."""
        self._options["validator"] = func
        return self

    def fmt(self, func: Callable[[Any], str]) -> "Column":
        """Format a raw cell value with a one-argument callable returning a string."""
        self._options["formatter"] = func
        return self

    def _typed(self, kind: ColumnType, format_spec: str | None = None) -> "Column":
        self._options.update(type=kind, format=format_spec)
        self._options.pop("badge_colors", None)
        return self

    def text(self) -> "Column":
        """Display plain text, the default."""
        return self._typed("text")

    def integer(self, format: str | None = None) -> "Column":
        """Display whole numbers with an optional Python format specifier."""
        return self._typed("integer", format)

    def number(self, format: str | None = None) -> "Column":
        """Display numbers with an optional Python format specifier."""
        return self._typed("number", format)

    def currency(self, *, symbol: str = "£", format: str | None = None) -> "Column":
        """Display currency with a symbol and optional numeric format specifier."""
        self._options["currency_symbol"] = symbol
        return self._typed("currency", format)

    def percentage(
        self,
        *,
        format: str | None = None,
        percentage_input: Literal["fraction", "points"] = "fraction",
    ) -> "Column":
        """Display fractions or percentage points with a Python percentage specifier."""
        self._options["percentage_input"] = percentage_input
        return self._typed("percentage", format)

    def date(self, fmt: str | None = None) -> "Column":
        """Display native dates with an optional strftime pattern."""
        return self._typed("date", fmt)

    def datetime(self, fmt: str | None = None) -> "Column":
        """Display native datetimes with an optional strftime pattern."""
        return self._typed("datetime", fmt)

    def boolean(self) -> "Column":
        """Display boolean values as Yes or No."""
        return self._typed("boolean")

    def badge(self, colors: Mapping[str, str | tuple[str, str]] | None = None) -> "Column":
        """Display badges with optional single or light/dark background colours."""
        self._typed("badge")
        if colors is not None:
            self._options["badge_colors"] = colors
        return self


ColumnDefinition: TypeAlias = str | ColumnConfig | Mapping[str, Any]


def _column_from_mapping(definition: Mapping[str, Any]) -> ColumnConfig:
    options = dict(definition)
    key = options.get("key", "<unknown>")
    for alias, canonical, kind in (
        ("align", "alignment", None),
        ("date_format", "format", "date"),
        ("datetime_format", "format", "datetime"),
        ("badge_colors", "badges", "badge"),
    ):
        if alias not in options:
            continue
        if canonical in options:
            raise TypeError(f"{key}: supply only one of {alias!r} and {canonical!r}")
        if kind is not None and options.get("type") != kind:
            raise TypeError(f"{key}: {alias} requires type={kind!r}")
        value = options.pop(alias)
        options[canonical] = _badge_styles(key, value) if alias == "badge_colors" else value
    try:
        return ColumnConfig(**options)
    except TypeError as error:
        raise TypeError(f"Invalid column definition: {error}") from error


def _badge_styles(key: str, colors: Any) -> dict[str, BadgeStyle]:
    if not isinstance(colors, Mapping):
        raise TypeError(f"{key}: badge_colors must be a mapping")
    styles = {}
    for value, color in colors.items():
        if isinstance(color, str):
            styles[value] = BadgeStyle(background=color, dark_background=color)
        elif (
            isinstance(color, (tuple, list))
            and len(color) == 2
            and all(isinstance(item, str) for item in color)
        ):
            styles[value] = BadgeStyle(background=color[0], dark_background=color[1])
        else:
            raise TypeError(f"{key}: badge_colors values must be a colour or a light/dark pair")
    return styles


class ColumnLayoutEntry(TypedDict):
    """One column's presentation state in a saved layout."""

    key: str
    width: int
    visible: bool
    sizing: Literal["fixed", "interactive", "stretch"]


class ColumnLayout(TypedDict):
    """JSON-compatible column order, sizing and visibility."""

    version: Literal[1]
    columns: list[ColumnLayoutEntry]


def normalize_columns(definitions: Sequence[ColumnDefinition]) -> tuple[ColumnConfig, ...]:
    if not isinstance(definitions, Sequence) or isinstance(definitions, (str, bytes)):
        raise TypeError("columns must be a sequence of column definitions")
    if not definitions:
        raise ValueError("At least one column is required")
    columns = []
    keys = set()
    for definition in definitions:
        if isinstance(definition, str):
            column = ColumnConfig(definition)
        elif isinstance(definition, ColumnConfig):
            column = definition
        elif isinstance(definition, Mapping):
            column = _column_from_mapping(definition)
        else:
            raise TypeError("Each column must be a name, mapping or ColumnConfig")
        if column.key in keys:
            raise ValueError(f"Duplicate column key: {column.key!r}")
        keys.add(column.key)
        columns.append(column)
    return tuple(columns)
