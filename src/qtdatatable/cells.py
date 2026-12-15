"""Operate on visible cells, translating all coordinates before a batch edit."""

import csv
import re
from io import StringIO
from typing import TYPE_CHECKING

from PySide6.QtCore import QItemSelection, QItemSelectionModel, Qt
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
)

from .model import RowData, RowId, contiguous_ranges

if TYPE_CHECKING:
    from .table import DataTable


def select_rectangle(
    table: "DataTable", start_id: RowId, start_key: str, end_id: RowId, end_key: str
) -> None:
    table._model.check_thread()
    if not table._cell_mode:
        raise ValueError("Use selection_mode='cells' for rectangular selection")
    keys = table.get_column_keys(visible=True)
    left, right = sorted([keys.index(start_key), keys.index(end_key)])
    start = table._display_index(start_id)
    end = table._display_index(end_id)
    if not start.isValid() or not end.isValid():
        raise ValueError("Both rows must be visible")
    top, bottom = sorted([start.row(), end.row()])
    selection = QItemSelection()
    for first, last in contiguous_ranges(
        sorted(table._column_indexes[k] for k in keys[left : right + 1])
    ):
        selection.select(table._proxy.index(top, first), table._proxy.index(bottom, last))
    model = table._view.selectionModel()
    flags = QItemSelectionModel.SelectionFlag
    model.setCurrentIndex(
        table._proxy.index(top, table._column_indexes[keys[left]]), flags.NoUpdate
    )
    model.select(selection, flags.ClearAndSelect)


def selected_cells(table: "DataTable") -> list[tuple[RowId, str]]:
    table._model.check_thread()
    keys = table.get_column_keys(visible=True)
    selection = table._view.selectionModel()
    result = []
    for row in table._selected_source_rows():
        ident = table._model.id_at(row)
        index = table._display_index(ident)
        for key in keys:
            if selection.isSelected(index.siblingAtColumn(table._column_indexes[key])):
                result.append((ident, key))
    return result


def copy_cells(table: "DataTable", formatted: bool) -> None:
    selected: dict[RowId, RowData] = {}
    used = set()
    for ident, key in selected_cells(table):
        used.add(key)
        selected.setdefault(ident, {})[key] = table.get_cell(ident, key, formatted=formatted)
    if selected:
        keys = [key for key in table.get_column_keys(visible=True) if key in used]
        output = StringIO(newline="")
        writer = csv.writer(output, dialect="excel-tab")
        writer.writerows([row.get(k) for k in keys] for row in selected.values())
        QApplication.clipboard().setText(output.getvalue().removesuffix("\r\n"))


def replace_text(
    table: "DataTable",
    text: str,
    replacement: str | None,
    *,
    all_matches: bool,
    case_sensitive: bool,
    column_key: str | None,
) -> int:
    table._model.check_thread()
    if not text:
        raise ValueError("Enter text to find")
    keys = table.get_column_keys(visible=True)
    if column_key is not None:
        if column_key not in keys:
            raise ValueError("Choose a visible column")
        keys = [column_key]
    targets = []
    for k in keys:
        i = table._column_indexes[k]
        c = table._columns[i]
        if table._model.editable_columns[i] and c.type in ("text", "badge") and not c.choices:
            targets.append((k, i))
    pattern = re.compile(re.escape(text), 0 if case_sensitive else re.IGNORECASE)
    edits: dict[RowId, RowData] = {}
    count = 0
    current = table._view.currentIndex()
    header = table._view.horizontalHeader()
    # A single replacement includes the current cell. Find Next starts just after it.
    pivot = (current.row(), header.visualIndex(current.column())) if current.isValid() else (-1, -1)
    for wrapped in [False] if all_matches else [False, True]:
        for row, source in enumerate(table._source_rows("visible")):
            for key, i in targets:
                if not all_matches:
                    pos = (row, header.visualIndex(i))
                    before = pos <= pivot if replacement is None else pos < pivot
                    if before != wrapped:
                        continue
                raw = table._model.value_at(source, key)
                if not isinstance(raw, str) or not pattern.search(raw):
                    continue
                if replacement is None:
                    index = table._proxy.index(row, i)
                    table._view.setCurrentIndex(index)
                    table._view.scrollTo(index)
                    return 1
                value, n = pattern.subn(lambda _: replacement, raw, count=0 if all_matches else 1)
                edits.setdefault(table._model.id_at(source), {})[key] = value
                count += n
                if not all_matches:
                    table._model.edit_rows(edits)
                    return count
    table._model.edit_rows(edits)
    return count


class ReplaceDialog(QDialog):
    def __init__(self, table: "DataTable"):
        super().__init__(table)
        self.setWindowTitle(self.tr("Find and replace"))
        self.table = table
        layout = QFormLayout(self)
        self.query = QLineEdit(self)
        self.replacement = QLineEdit(self)
        layout.addRow(self.tr("Find"), self.query)
        layout.addRow(self.tr("Replace with"), self.replacement)
        self.match_case = QCheckBox(self.tr("Match case"), self)
        layout.addRow(self.match_case)
        self.feedback = QLabel(self.tr("Searches visible, editable text cells."), self)
        self.feedback.setTextFormat(Qt.TextFormat.PlainText)
        layout.addRow(self.feedback)
        buttons = QHBoxLayout()
        for caption, mode in [
            (self.tr("Find next"), "find"),
            (self.tr("Replace"), "one"),
            (self.tr("Replace all"), "all"),
        ]:
            button = QPushButton(caption, self)
            button.clicked.connect(lambda checked=False, action=mode: self.run(action))
            buttons.addWidget(button)
        layout.addRow(buttons)

    def run(self, mode: str) -> None:
        try:
            text = self.query.text()
            case = self.match_case.isChecked()
            if mode == "find":
                found = self.table.find_next(text, case_sensitive=case)
                self.feedback.setText(self.tr("Match selected") if found else self.tr("No match"))
            else:
                count = self.table.replace_text(
                    text, self.replacement.text(), all_matches=mode == "all", case_sensitive=case
                )
                self.feedback.setText(self.tr("Replaced {n} occurrences").format(n=count))
        except (ValueError, TypeError, ArithmeticError) as error:
            self.feedback.setText(str(error))
