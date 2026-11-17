"""Load a SQLite query with DataTable's background loader."""

import sqlite3
from contextlib import closing

from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from qtdatatable import Column, DataTable, RowData, TableColumn, rows_from_cursor


def fetch_jobs() -> list[RowData]:
    with closing(sqlite3.connect(":memory:")) as connection:
        with closing(
            connection.execute(
                "SELECT 42 AS job_id, 'Afon' AS customer, 'Pending' AS status "
                "UNION ALL SELECT 43, 'Meridian', 'Completed'"
            )
        ) as cursor:
            return rows_from_cursor(cursor)


class JobRegister(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.table = DataTable(
            self,
            columns=[
                TableColumn("customer", title="Customer", stretch=True),
                Column("status").title("Status").badge(),
            ],
            row_key="job_id",
            accessible_name="Job register",
        )
        reload = QPushButton("Load jobs", self)
        reload.clicked.connect(self.load)
        cancel = QPushButton("Cancel load", self)
        cancel.clicked.connect(self.table.cancel_load)
        layout = QVBoxLayout(self)
        layout.addWidget(reload)
        layout.addWidget(cancel)
        layout.addWidget(self.table)

    def load(self) -> None:
        self.table.load_async(fetch_jobs)


def main() -> None:
    app = QApplication([])
    window = JobRegister()
    window.resize(550, 310)
    window.show()
    window.load()
    app.exec()


if __name__ == "__main__":
    main()
