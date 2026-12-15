"""Read spreadsheet rows and validate the entire append before notifying Qt."""

import csv
from collections.abc import Generator, Iterable, Mapping, Sequence
from datetime import datetime
from typing import Any

from .columns import ColumnConfig
from .editing import parse_input, validate_value
from .exporters import ExportPath
from .model import DataTableModel, RowData, RowId, copy_row


class ImportValidationError(ValueError):
    """One or more invalid file rows. The errors tuple includes file row numbers."""

    def __init__(self, errors: Sequence[str]) -> None:
        self.errors = tuple(errors)
        super().__init__("\n".join(errors))


def read_csv(path: ExportPath, delimiter: str) -> Generator[list[str], None, None]:
    with open(path, encoding="utf-8-sig", newline="") as handle:
        reader = csv.reader(handle, delimiter=delimiter, strict=True)
        try:
            yield from reader
        except csv.Error as error:
            raise ImportValidationError([f"CSV line {reader.line_num}: {error}"]) from error


def read_excel(path: ExportPath, sheet: str | None) -> Generator[tuple[Any, ...], None, None]:
    try:
        from openpyxl import load_workbook
    except ImportError as error:
        raise ImportError('Excel import requires pip install "QtDataTable[excel]"') from error
    workbook = load_workbook(path, read_only=True, keep_links=False)
    try:
        source = workbook[sheet] if sheet is not None else workbook.active
        for number, cells in enumerate(source.iter_rows(), 1):
            if any(c.data_type in ("f", "e") for c in cells):
                raise ImportValidationError(
                    [f"Row {number}: use literal values instead of formulas or errors"]
                )
            yield tuple(c.value for c in cells)
    finally:
        workbook.close()


def _mapping(
    headers: Sequence[Any], model: DataTableModel, mapping: Mapping[str, str] | None
) -> dict[int, str]:
    if not headers or any(not isinstance(h, str) or not h.strip() for h in headers):
        raise ValueError("Provide a non-blank header for each column")
    if len(set(headers)) != len(headers):
        raise ValueError("Duplicate file headings")
    allowed = {
        c.key for c in model.columns if not c.compute and c.presentation not in ("icon", "button")
    }
    if model.row_key:
        allowed.add(model.row_key)
    targets = {}
    if mapping is None:
        for h in headers:
            keys = [c.key for c in model.columns if c.title == h]
            if h in allowed:
                targets[h] = h
            elif len(keys) == 1:
                if keys[0] in allowed:
                    targets[h] = keys[0]
            else:
                raise ValueError(f"Unknown or ambiguous heading {h!r}, provide a mapping")
    else:
        if set(mapping) - set(headers):
            raise ValueError("Mapped heading missing from file")
        targets = dict(mapping)
    if not targets or set(targets.values()) - allowed or len(set(targets.values())) != len(targets):
        raise ValueError("Use distinct, writable import keys")
    if model.row_key and model.row_key not in targets.values():
        raise ValueError(f"Include the row key {model.row_key!r}")
    return {i: targets[h] for i, h in enumerate(headers) if h in targets}


def _parse(raw: Any, column: ColumnConfig) -> Any:
    value: Any
    if raw is None or raw == "":
        value = None
    elif column.type == "date" and isinstance(raw, datetime):
        value = raw.date()
    elif column.type == "text" and not column.choices and not isinstance(raw, str):
        # A plain column can hold mixed scalar types, including numeric Excel IDs.
        value = raw
    else:
        value = parse_input(raw, column)
    validate_value(value, column)
    return value


def append_file(
    model: DataTableModel, rows: Iterable[Sequence[Any]], mapping: Mapping[str, str] | None
) -> list[RowId]:
    model.check_thread()
    stream = iter(rows)
    headers = next(stream, ())
    fields = _mapping(headers, model, mapping)
    columns = {c.key: c for c in model.columns}
    seen: set[RowId] = set()
    errors: list[str] = []
    batch = model.schema.prepare((), model.next_id)
    for number, cells in enumerate(stream, 2):
        if all(v is None or v == "" for v in cells):
            continue
        if len(cells) != len(headers):
            errors.append(f"Row {number}: expected {len(headers)} cells, got {len(cells)}")
            continue
        record: RowData = {}
        key = ""
        try:
            for i, key in fields.items():
                raw = cells[i]
                record[key] = _parse(raw, columns[key]) if key in columns else raw
            for key, column in columns.items():
                if key not in record and column.compute is None:
                    validate_value(None, column)
            key = model.row_key or ""
            prepared = model.schema.prepare([record], batch.next_id)
            item = prepared.records[0]
            if model.has_row(item.id) or item.id in seen:
                raise ValueError(f"Duplicate row ID {item.id!r}")
            for key, column in columns.items():
                if column.row_validator:
                    message = column.row_validator(item.data.get(key), copy_row(item.data))
                    if message is not None:
                        raise ValueError(message)
        except (ValueError, TypeError, ArithmeticError, KeyError) as error:
            # The schema sees a single record, so use the file's row number.
            message = str(error).removeprefix("Row 1: ")
            field = f" ({key})" if key else ""
            errors.append(f"Row {number}{field}: {message}")
            continue
        seen.add(item.id)
        batch.records.append(item)
        batch.next_id = prepared.next_id
    if errors:
        raise ImportValidationError(errors)
    return model.append_prepared(batch)
