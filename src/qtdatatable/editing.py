"""Parse values entered through table controls."""

from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from .columns import NUMERIC_TYPES, ColumnConfig
from .formatters import format_value


def validate_value(value: Any, column: ColumnConfig) -> None:
    """Use the same display and field checks for file imports and editor input."""
    format_value(value, column)
    for check in (*column.checks, column.validator):
        if check is not None:
            message = check(value)
            if message is not None:
                raise ValueError(message)


def parse_input(value: Any, column: ColumnConfig) -> Any:
    """Parse raw numeric, ISO temporal, boolean or free-text input."""
    kind = column.type
    if value is None:
        return None
    if column.choices:
        if value == "":
            return None
        for key in column.choices:
            if type(value) is type(key) and value == key:
                return key
        for key, label in column.choices.items():
            if value in (label, str(key)):
                return key
        raise ValueError("Choose a listed value")
    if kind in ("text", "badge"):
        if not isinstance(value, str):
            raise ValueError("Enter text")
        return value
    text = str(value).strip()
    if not text:
        return None
    if kind in NUMERIC_TYPES:
        try:
            number = Decimal(text)
        except InvalidOperation:
            raise ValueError("Enter a number using a decimal point") from None
        if not number.is_finite():
            raise ValueError("Enter a finite number")
        if number and number.adjusted() >= 1000:
            raise ValueError("Enter a number with at most 1,000 digits before the decimal point")
        if kind == "integer":
            if number != number.to_integral_value():
                raise ValueError("Enter a whole number")
            return int(number)
        return number
    if kind == "boolean":
        match text.casefold():
            case "yes" | "true" | "1":
                return True
            case "no" | "false" | "0":
                return False
            case _:
                raise ValueError("Enter Yes or No")
    if kind == "date":
        try:
            return date.fromisoformat(text)
        except ValueError:
            raise ValueError("Enter a date such as 2026-11-17") from None
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        raise ValueError("Enter a date and time such as 2026-11-17 09:30") from None
