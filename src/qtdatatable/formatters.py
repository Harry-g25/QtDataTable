"""Display formatting for the supported column types."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from functools import lru_cache
from typing import Any

from PySide6.QtCore import QCoreApplication, QDate, QDateTime, QLocale, QTime, QTimeZone

from .columns import NUMERIC_TYPES, BadgeStyle, ColumnConfig

_DEFAULT_BADGE = BadgeStyle(
    foreground="#384b61", dark_foreground="#ffffff", background="#e4e9f0", dark_background="#475569"
)
_BADGES = {
    "completed": BadgeStyle(
        foreground="#00593e",
        dark_foreground="#ffffff",
        background="#c6f2da",
        dark_background="#17744b",
    ),
    "in progress": BadgeStyle(
        foreground="#143f91",
        dark_foreground="#ffffff",
        background="#bcd6fb",
        dark_background="#225ea8",
    ),
    "pending": BadgeStyle(
        foreground="#764500",
        dark_foreground="#ffffff",
        background="#fff0c6",
        dark_background="#73520f",
    ),
    "failed": BadgeStyle(
        foreground="#9f2233",
        dark_foreground="#ffffff",
        background="#ffdcdf",
        dark_background="#a23846",
    ),
    "cancelled": _DEFAULT_BADGE,
}


def badge_style(value: Any, column: ColumnConfig) -> BadgeStyle:
    """Resolve a configured or built-in style using case-insensitive status names."""
    key = str(value).casefold()
    override = column.badges.get(key)
    if isinstance(override, BadgeStyle):
        return override
    return _BADGES.get(key, _DEFAULT_BADGE)


@lru_cache(maxsize=32)
def _locale(name: str) -> QLocale:
    return QLocale(name)


def _number(text: str, column: ColumnConfig) -> str:
    if not column.locale_name or column.format:
        return text
    loc = _locale(column.locale_name)
    symbols: dict[str, str | int | None] = {
        ",": loc.groupSeparator(),
        ".": loc.decimalPoint(),
        "%": loc.percent(),
    }
    return text.translate(str.maketrans(symbols))


def format_value(value: Any, column: ColumnConfig) -> str:
    """Format a cell without changing its raw value; mixed values use plain text."""
    if column.action_label is not None:
        return column.action_label
    if value is None or value == "":
        return ""
    if column.formatter is not None:
        text = column.formatter(value)
        if not isinstance(text, str):
            raise TypeError(f"{column.key}: formatter must return a string")
        return text
    if column.choices:
        return column.choices.get(value, str(value))
    if column.presentation == "duration" and isinstance(value, int):
        minutes, seconds = divmod(abs(value), 60)
        hours, minutes = divmod(minutes, 60)
        return f"{'-' if value < 0 else ''}{hours:02}:{minutes:02}:{seconds:02}"
    kind = column.type
    if kind == "badge":
        style = badge_style(value, column)
        return str(value) if style.label is None else style.label
    if kind == "boolean" and isinstance(value, bool):
        return QCoreApplication.translate("DataTable", "Yes" if value else "No")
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
            return _number(format(number, column.format or ",.0f"), column)
        if kind == "percentage":
            if column.percentage_input == "points":
                parts = number.as_tuple()
                assert isinstance(parts.exponent, int)
                try:
                    number = Decimal((parts.sign, parts.digits, parts.exponent - 2))
                except InvalidOperation:
                    return str(value)
            return _number(format(number, column.format or ".0%"), column)
        text = _number(format(number, column.format or ",.2f"), column)
        if kind == "currency":
            if column.locale_name and not column.format:
                loc = _locale(column.locale_name)
                # Follow local symbol placement while preserving Decimal precision.
                example = loc.toCurrencyString(1.0, column.currency_symbol, 2)
                template = loc.toString(1.0, "f", 2)
                if template in example:
                    return ("-" if text.startswith("-") else "") + example.replace(
                        template, text.lstrip("-")
                    )
            if text.startswith("-"):
                return f"-{column.currency_symbol}{text[1:]}"
            return f"{column.currency_symbol}{text}"
        return text
    if kind == "date" and isinstance(value, date):
        if column.locale_name and not column.format:
            return _locale(column.locale_name).toString(
                QDate(value.year, value.month, value.day), QLocale.FormatType.ShortFormat
            )
        if column.format is None and value.year >= 1000 and type(value) in (date, datetime):
            return date.isoformat(value)
        return value.strftime(column.format or "%Y-%m-%d")
    if kind == "datetime" and isinstance(value, datetime):
        if column.locale_name and not column.format:
            # Keep the supplied wall time, as the Python datetime overload does.
            local_datetime = QDateTime(
                QDate(value.year, value.month, value.day),
                QTime(value.hour, value.minute, value.second, value.microsecond // 1000),
                QTimeZone(QTimeZone.Initialization.LocalTime),
            )
            return _locale(column.locale_name).toString(
                local_datetime, QLocale.FormatType.ShortFormat
            )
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
