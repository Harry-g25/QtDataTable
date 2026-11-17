"""Write tabular data to files, replacing the destination only after success."""

import csv
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import CancelledError
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from os import PathLike
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, TypeAlias

ExportPath: TypeAlias = str | PathLike[str]
CancelCheck: TypeAlias = Callable[[], bool]


@dataclass(frozen=True, slots=True)
class ExportSnapshot:
    """Owned export data that may be handed to a worker for file writing."""

    headings: tuple[str, ...]
    rows: tuple[tuple[Any, ...], ...]

    def write_csv(self, path: ExportPath, *, cancelled: CancelCheck | None = None) -> None:
        """Write this snapshot atomically as CSV, optionally checking for cancellation."""
        write_csv(path, self.headings, self.rows, cancelled=cancelled)

    def write_excel(self, path: ExportPath, *, cancelled: CancelCheck | None = None) -> None:
        """Write this snapshot atomically as XLSX using the optional Excel dependency."""
        write_excel(path, self.headings, self.rows, cancelled=cancelled)


def _check_cancelled(cancelled: CancelCheck | None) -> None:
    if cancelled is not None and cancelled():
        raise CancelledError()


def _write_atomically(
    path: ExportPath, write: Callable[[Path], None], cancelled: CancelCheck | None
) -> None:
    _check_cancelled(cancelled)
    target = Path(path)
    with NamedTemporaryFile(dir=target.parent, suffix=target.suffix, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        write(temporary)
        _check_cancelled(cancelled)
        temporary.replace(target)
    finally:
        temporary.unlink(missing_ok=True)


def write_csv(
    path: ExportPath,
    headings: Sequence[str],
    rows: Iterable[Sequence[Any]],
    *,
    cancelled: CancelCheck | None = None,
) -> None:
    """Write raw values and headings as UTF-8 CSV."""

    def write(target: Path) -> None:
        with target.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.writer(handle)
            writer.writerow(headings)
            if cancelled is None:
                writer.writerows(rows)
            else:
                for row in rows:
                    _check_cancelled(cancelled)
                    writer.writerow(row)

    _write_atomically(path, write, cancelled)


def write_excel(
    path: ExportPath,
    headings: Sequence[str],
    rows: Iterable[Sequence[Any]],
    *,
    cancelled: CancelCheck | None = None,
) -> None:
    """Write raw values and headings using the optional Excel dependency."""
    try:
        from openpyxl import Workbook
        from openpyxl.cell import WriteOnlyCell
    except ImportError as error:
        raise ImportError('Excel export requires pip install "QtDataTable[excel]"') from error

    def write(target: Path) -> None:
        workbook = Workbook(write_only=True)
        worksheet = workbook.create_sheet("Data")

        def excel_cell(value: Any) -> Any:
            if isinstance(value, datetime) and value.utcoffset() is not None:
                value = value.isoformat()
            if value is not None and not isinstance(value, (str, int, float, Decimal, date)):
                value = str(value)
            if isinstance(value, str):
                cell = WriteOnlyCell(worksheet, value=value)
                cell.data_type = "s"
                return cell
            return value

        try:
            worksheet.append([excel_cell(title) for title in headings])
            for row in rows:
                _check_cancelled(cancelled)
                worksheet.append([excel_cell(value) for value in row])
            _check_cancelled(cancelled)
            workbook.save(target)
        finally:
            try:
                if not worksheet.closed and worksheet._writer is not None:
                    worksheet.close()
            finally:
                # openpyxl normally removes its XML spool during save. Also
                # remove it when iteration or cancellation prevents that save.
                writer = worksheet._writer
                if writer is not None and Path(writer.out).is_file():
                    writer.cleanup()
                workbook.close()

    _write_atomically(path, write, cancelled)
