"""Shared, serialisable predicates for local and query-backed tables."""

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any, Literal, TypeAlias

from .columns import ColumnConfig
from .formatters import format_value
from .order import sort_key

Operator = Literal["exact", "contains", "in", "range", "null", "last_days"]


@dataclass(frozen=True, slots=True)
class Filter:
    """A raw-value comparison. Ranges use value and maximum as inclusive bounds."""

    key: str
    op: Operator
    value: Any = None
    maximum: Any = None


@dataclass(frozen=True, slots=True)
class FilterGroup:
    """Combine nested expressions using and/or."""

    mode: Literal["and", "or"]
    items: Sequence["Expression"]


Expression: TypeAlias = Filter | FilterGroup
Predicate = Callable[[Mapping[str, Any]], bool]


def exact_match(value: Any, expected: Any) -> bool:
    if isinstance(value, bool) != isinstance(expected, bool):
        return False
    if (
        isinstance(value, Decimal)
        and value.is_nan()
        or isinstance(expected, Decimal)
        and expected.is_nan()
    ):
        return False
    if isinstance(value, float) and isinstance(expected, Decimal):
        return Decimal(str(value)) == expected
    if isinstance(expected, float) and isinstance(value, Decimal):
        return Decimal(str(expected)) == value
    return bool(value == expected)


def uses_formatter(column: ColumnConfig) -> bool:
    return bool(
        column.type != "text"
        or column.format is not None
        or column.formatter
        or column.choices
        or column.action_label
    )


def needs_display(value: Any, column: ColumnConfig) -> bool:
    if (
        column.formatter
        or column.format
        or column.choices
        or column.action_label
        or column.locale_name
    ):
        return True
    if column.type == "date" and type(value) is date and value.year >= 1000:
        return False
    if (
        column.type == "integer"
        and type(value) is int
        and -1000 < value < 1000
        and column.presentation != "duration"
    ):
        return False
    return column.type != "text"


def contains(value: Any, column: ColumnConfig | None, query: str) -> bool:
    return value is not None and (
        query in str(value).casefold()
        or (
            column is not None
            and needs_display(value, column)
            and query in format_value(value, column).casefold()
        )
    )


def date_bounds(days: Any) -> tuple[date, date]:
    if type(days) is not int or days < 1:
        raise ValueError("last_days requires a positive number of days")
    today = date.today()
    return today - timedelta(days=days - 1), today


def compile_filter(expr: Expression, columns: Mapping[str, ColumnConfig]) -> Predicate:
    if isinstance(expr, FilterGroup):
        if expr.mode not in ("and", "or") or not expr.items:
            raise ValueError("Use a non-empty and/or filter group")
        tests = [compile_filter(f, columns) for f in expr.items]
        combine = all if expr.mode == "and" else any
        return lambda row: combine(test(row) for test in tests)
    if not isinstance(expr, Filter):
        raise TypeError("Expected Filter or FilterGroup")
    key = expr.key
    column = columns[key]
    if not column.filterable:
        raise ValueError(f"{key}: column is not filterable")
    expected = expr.value
    if expr.op != "range" and expr.maximum is not None:
        raise ValueError("Only range filters accept a maximum")
    if expr.op == "contains" and not isinstance(expected, (str, int, float, Decimal, date)):
        raise TypeError("Contains requires a scalar value")
    if expr.op == "exact":
        hash(expected)
        return lambda row: exact_match(row.get(key), expected)
    if expr.op == "contains":
        query = str(expected).casefold()
        return lambda row: contains(row.get(key), column, query)
    if expr.op == "in":
        if not isinstance(expected, (list, tuple, set, frozenset)):
            raise TypeError("Membership requires a collection")
        for v in expected:
            hash(v)
        return lambda row: any(exact_match(row.get(key), v) for v in expected)
    if expr.op == "null" and type(expected) is bool:
        return lambda row: (row.get(key) is None) == expected
    if expr.op in ("range", "last_days"):
        minimum, maximum = (
            date_bounds(expected) if expr.op == "last_days" else (expected, expr.maximum)
        )
        if expr.op == "last_days":
            maximum = datetime.combine(maximum, datetime.max.time())
        lower = sort_key(minimum, (4, 0)) if minimum is not None else None
        upper = sort_key(maximum, (4, 0)) if maximum is not None else None
        bounds = [v for v in (lower, upper) if v is not None]
        if not bounds or any(v[0] not in (0, 1) or v[0] != bounds[0][0] for v in bounds):
            raise ValueError("Provide at least one bound from a single numeric or date/time group")
        if lower is not None and upper is not None and lower > upper:
            raise ValueError("minimum must be less than or equal to maximum")

        def matches(row: Mapping[str, Any]) -> bool:
            actual = sort_key(row.get(key), (4, 0))
            return (
                actual[0] == bounds[0][0]
                and (lower is None or actual >= lower)
                and (upper is None or actual <= upper)
            )

        return matches
    raise ValueError("Invalid filter operator or value")


def describe(expr: Expression, columns: Mapping[str, ColumnConfig]) -> str:
    if isinstance(expr, FilterGroup):
        return "(" + f" {expr.mode} ".join(describe(child, columns) for child in expr.items) + ")"
    column = columns[expr.key]
    value = expr.value
    if expr.op == "range":
        label = f"{value if value is not None else '…'} – {expr.maximum if expr.maximum is not None else '…'}"
    elif expr.op == "null":
        label = "missing" if value else "present"
    elif expr.op == "in":
        label = ", ".join(column.choices.get(v, str(v)) for v in value)
    elif expr.op == "last_days":
        label = f"last {value} days"
    else:
        label = ("contains " if expr.op == "contains" else "") + column.choices.get(
            value, str(value)
        )
    return f"{column.title} · {label}"


def encode(value: Any) -> Any:
    if isinstance(value, FilterGroup):
        return {"mode": value.mode, "items": encode(value.items)}
    if isinstance(value, Filter):
        return {
            "key": value.key,
            "op": value.op,
            "value": encode(value.value),
            "maximum": encode(value.maximum),
        }
    if isinstance(value, (list, tuple, set, frozenset)):
        return [encode(v) for v in value]
    if isinstance(value, (date, Decimal)):
        return {"type": type(value).__name__, "text": str(value)}
    return value


def decode(value: Any) -> Any:
    if isinstance(value, list):
        return [decode(v) for v in value]
    if isinstance(value, dict):
        if "mode" in value:
            return FilterGroup(value["mode"], decode(value["items"]))
        if "op" in value:
            return Filter(
                value["key"], value["op"], decode(value["value"]), decode(value["maximum"])
            )
        converters: dict[str, Callable[[str], Any]] = {
            "date": date.fromisoformat,
            "datetime": datetime.fromisoformat,
            "Decimal": Decimal,
        }
        return converters[value["type"]](value["text"])
    return value
