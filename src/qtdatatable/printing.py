"""Qt handles page metrics and repeated THEAD sections when printing rich text."""

from collections.abc import Iterable, Mapping, Sequence
from html import escape
from typing import Any

from PySide6.QtGui import QTextDocument
from PySide6.QtPrintSupport import QPrinter

from .columns import ColumnConfig
from .formatters import format_value


def print_table(
    printer: QPrinter, columns: Sequence[ColumnConfig], rows: Iterable[Mapping[str, Any]]
) -> None:
    if not printer.isValid():
        raise ValueError("Invalid printer")
    document = QTextDocument()
    header = "".join(f"<th>{escape(c.title or c.key)}</th>" for c in columns)
    body = "".join(
        "<tr>"
        + "".join(f"<td>{escape(format_value(row.get(c.key), c))}</td>" for c in columns)
        + "</tr>"
        for row in rows
    )
    document.setHtml(
        f'<table width="100%" cellpadding="4" border="1" cellspacing="0"><thead><tr>{header}</tr></thead>{body}</table>'
    )
    document.print_(printer)
    if printer.printerState() == QPrinter.PrinterState.Error:
        raise OSError("Printing failed")
