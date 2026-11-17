"""Conversion helpers for DB-API query results."""

from collections.abc import Iterable, Mapping, Sequence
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
    description = getattr(cursor, "description", None)
    if not description:
        raise ValueError("Cursor has no result metadata. Execute a query that returns rows first.")
    names = [column[0] for column in description]
    if any(not isinstance(name, str) for name in names):
        raise ValueError("Cursor result column names must be strings")
    if len(set(names)) != len(names):
        raise ValueError("Duplicate result column names. Use unique aliases in the query.")

    rows = []
    for index, row in enumerate(cursor.fetchall(), start=1):
        if isinstance(row, Mapping):
            rows.append(dict(row))
        else:
            if len(row) != len(names):
                raise ValueError(
                    f"Result row {index}: expected {len(names)} values, got {len(row)}"
                )
            rows.append(dict(zip(names, row, strict=True)))
    return rows
