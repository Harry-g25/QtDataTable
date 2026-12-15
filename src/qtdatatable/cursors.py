"""Conversion helpers for DB-API query results."""

from collections.abc import Iterable, Iterator, Mapping, Sequence
from typing import Any, Protocol

from .model import RowData


class _Cursor(Protocol):
    @property
    def description(self) -> Sequence[Sequence[Any]] | None: ...

    def fetchall(self) -> Iterable[Any]: ...


def rows_from_cursor(cursor: _Cursor) -> list[RowData]:
    """Read remaining query rows into plain dictionaries without closing the cursor.

    Use cursor.description for positional rows and sqlite3.Row, and preserve
    mapping keys and raw values. The query must have unique result column names.
    """
    names = column_names(cursor)
    return list(_convert(cursor.fetchall(), names))


class BatchCursor(Protocol):
    """Minimum DB-API protocol for batched row conversion."""

    @property
    def description(self) -> Sequence[Sequence[Any]] | None: ...
    def fetchmany(self, size: int, /) -> Sequence[Any]: ...


def iter_rows_from_cursor(cursor: BatchCursor, batch_size: int = 1000) -> Iterator[RowData]:
    """Yield dictionaries using fetchmany without closing the caller's cursor."""
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError("batch_size must be a positive integer")
    names = column_names(cursor)

    def batches() -> Iterator[Any]:
        while batch := cursor.fetchmany(batch_size):
            yield from batch

    yield from _convert(batches(), names)


def column_names(cursor: object) -> list[str]:
    description = getattr(cursor, "description", None)
    if not description:
        raise ValueError("Cursor has no result metadata. Execute a query that returns rows first.")
    names = [column[0] for column in description]
    if any(not isinstance(name, str) for name in names):
        raise ValueError("Cursor result column names must be strings")
    if len(set(names)) != len(names):
        raise ValueError("Duplicate result column names. Use unique aliases in the query.")

    return names


def _convert(rows: Iterable[Any], names: list[str]) -> Iterator[RowData]:
    for index, row in enumerate(rows, start=1):
        if isinstance(row, Mapping):
            yield dict(row)
        else:
            if len(row) != len(names):
                raise ValueError(
                    f"Result row {index}: expected {len(names)} values, got {len(row)}"
                )
            yield dict(zip(names, row, strict=True))
