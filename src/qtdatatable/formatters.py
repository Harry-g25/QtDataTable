"""Display formatting for the supported column types."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from .columns import NUMERIC_TYPES, BadgeStyle, ColumnConfig

_DEFAULT_BADGE = BadgeStyle(background="#e4e9f0", dark_background="#475569")
_BADGES = {
    "completed": BadgeStyle(background="#c6f2da", dark_background="#17744b"),
    "in progress": BadgeStyle(background="#bcd6fb", dark_background="#225ea8"),
    "pending": BadgeStyle(background="#fff0c6", dark_background="#73520f"),
    "failed": BadgeStyle(background="#ffdcdf", dark_background="#a23846"),
    "cancelled": _DEFAULT_BADGE,
}


def badge_style(value: Any, column: ColumnConfig) -> BadgeStyle:
    """Resolve a configured or built-in style using case-insensitive status names."""
    key = str(value).casefold()
    override = column.badges.get(key)
    if isinstance(override, BadgeStyle):
        return override
    return _BADGES.get(key, _DEFAULT_BADGE)


def format_value(value: Any, column: ColumnConfig) -> str:
    """Format a cell without changing its raw value; mixed values use plain text."""
    if value is None or value == "":
        return ""
    if column.formatter is not None:
        text = column.formatter(value)
        if not isinstance(text, str):
            raise TypeError(f"{column.key}: formatter must return a string")
        return text
    kind = column.type
    if kind == "badge":
        style = badge_style(value, column)
        return str(value) if style.label is None else style.label
    if kind == "boolean" and isinstance(value, bool):
        return "Yes" if value else "No"
    if (
        kind in NUMERIC_TYPES
        and isinstance(value, (int, float, Decimal))
        and not isinstance(value, bool)
    ):
        number = Decimal(str(value)) if isinstance(value, float) else Decimal(value)
        if not number.is_finite() or number.adjusted() >= 1000:
            return str(value)
        if kind == "integer":
            if number != number.to_integral_value():
                return str(value)
            return format(number, column.format or ",.0f")
        if kind == "percentage":
            if column.percentage_input == "points":
                parts = number.as_tuple()
                assert isinstance(parts.exponent, int)
                try:
                    number = Decimal((parts.sign, parts.digits, parts.exponent - 2))
                except InvalidOperation:
                    return str(value)
            return format(number, column.format or ".0%")
        text = format(number, column.format or ",.2f")
        if kind == "currency":
            if text.startswith("-"):
                return f"-{column.currency_symbol}{text[1:]}"
            return f"{column.currency_symbol}{text}"
        return text
    if kind == "date" and isinstance(value, date):
        return value.strftime(column.format or "%Y-%m-%d")
    if kind == "datetime" and isinstance(value, datetime):
        return value.strftime(column.format or "%Y-%m-%d %H:%M")
    if kind == "text" and column.format is not None:
        return format(str(value), column.format)
    return str(value)


def validate_format(column: ColumnConfig) -> None:
    """Reject invalid format specifications before a cell is painted."""
    if column.format is None:
        return
    samples: dict[str, Any] = {
        "text": "text",
        "integer": 1,
        "number": Decimal("1.5"),
        "currency": Decimal("1.5"),
        "percentage": Decimal("0.25"),
        "date": date(2026, 1, 1),
        "datetime": datetime(2026, 1, 1, 12, 30),
    }
    if column.type not in samples:
        raise ValueError(f"{column.key}: format is unavailable for type {column.type!r}")
    try:
        format_value(samples[column.type], column)
    except ValueError as error:
        raise ValueError(f"{column.key}: invalid {column.type} format {column.format!r}") from error
