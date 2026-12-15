"""DB-API resources belong to the thread running each query."""

from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from .columns import Column, ColumnDefinition
from .cursors import column_names, iter_rows_from_cursor
from .model import RowData

Factory = Callable[[], Any]
Params = Mapping[str, Any] | Sequence[Any]
Converters = Mapping[str, Callable[[Any], Any]]


@dataclass(frozen=True, slots=True)
class Query:
    factory: Factory
    sql: str
    params: Params
    converters: Converters

    def rows(self, names: list[str] | None = None) -> Iterator[RowData]:
        with closing(self.factory()) as connection, closing(connection.cursor()) as cursor:
            cursor.execute(self.sql, self.params)
            if names is not None:
                names.extend(column_names(cursor))
            for row in iter_rows_from_cursor(cursor):
                for key, convert in self.converters.items():
                    row[key] = convert(row[key])
                yield row


def infer_columns(
    names: list[str],
    rows: list[RowData],
    exclude: Sequence[str],
    overrides: Mapping[str, ColumnDefinition],
) -> list[ColumnDefinition]:
    result: list[ColumnDefinition] = []
    if (set(exclude) | set(overrides)) - set(names):
        raise ValueError("Unknown query column")
    for key in names:
        if key in exclude:
            continue
        if key in overrides:
            result.append(overrides[key])
            continue
        column = Column(key).title(key.replace("_", " ").capitalize())
        types = {type(row[key]) for row in rows if row[key] is not None}
        builders: dict[type[Any], Callable[[], Column]] = {
            bool: column.boolean,
            int: column.integer,
            float: column.number,
            Decimal: column.number,
            date: column.date,
            datetime: column.datetime,
        }
        if len(types) == 1:
            builder = builders.get(types.pop())
            if builder:
                builder()
        result.append(column)
    return result


def rows_from_pandas(frame: Any) -> Iterator[RowData]:
    """Convert pandas missing scalars to None and unwrap numpy and Timestamp values."""
    import importlib

    pandas = importlib.import_module("pandas")
    if not frame.columns.is_unique:
        raise ValueError("Duplicate dataframe columns")

    def native(value: Any) -> Any:
        if pandas.api.types.is_scalar(value) and pandas.isna(value):
            return None
        if hasattr(value, "to_pydatetime"):
            return value.to_pydatetime()
        return value.item() if hasattr(value, "item") else value

    for values in frame.itertuples(index=False, name=None):
        yield {key: native(v) for key, v in zip(frame.columns, values, strict=True)}


def rows_from_polars(frame: Any) -> Iterator[RowData]:
    """Use Polars native Python scalars with None for nulls. Preserve NaN."""
    yield from frame.iter_rows(named=True)
