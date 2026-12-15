"""Run an editable sheet. Try selecting two cells and pasting a rectangle."""

from pathlib import Path
from zipfile import BadZipFile

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from qtdatatable import Column, DataTable, ImportValidationError, RowId


def make_sheet(settings: QSettings) -> DataTable:
    table = DataTable(
        columns=[
            Column("part").title("Part").editable().required().stretch(),
            Column("location").title("Location").editable().stretch(),
            Column("quantity").title("Quantity").integer().minimum(0).editable(),
        ],
        data=[["Bearing", "Rack A", 10], ["Gasket", "Rack B", 12], ["Seal", "Rack B", 4]],
        selection_mode="cells",
        show_changes=True,
        movable_columns=True,
        show_row_count=True,
    )
    table.bind_settings(settings, "stock/view-v1")
    table.set_shortcut("replace", "Ctrl+H")
    table.changes_changed.connect(lambda n: table.setWindowTitle(f"Stock · {n} unsaved rows"))
    table.setWindowTitle("Stock")
    table.resize(780, 390)

    def load(ids: list[RowId]) -> None:
        name, _ = QFileDialog.getOpenFileName(table, "Add stock", "", "Spreadsheet (*.csv *.xlsx)")
        if not name:
            return
        try:
            if Path(name).suffix.lower() == ".xlsx":
                table.import_excel(name)
            else:
                table.import_csv(name)
        except ImportValidationError as error:
            QMessageBox.warning(table, "Check these rows", "\n".join(error.errors[:10]))
        except (OSError, ImportError, ValueError, BadZipFile) as error:
            QMessageBox.warning(table, "Import failed", str(error))

    table.add_toolbar_action("Import", load)
    table.add_toolbar_action("Find and replace", lambda ids: table.show_find_replace())

    def undo(ids: list[RowId]) -> None:
        table.undo()

    table.add_toolbar_action("Undo", undo)
    table.add_toolbar_action("Revert", lambda ids: table.revert_changes())
    return table


if __name__ == "__main__":
    app = QApplication([])
    sheet = make_sheet(QSettings("QtDataTable", "Stock example"))
    sheet.show()
    raise SystemExit(app.exec())
