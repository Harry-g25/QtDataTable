"""Load a SQLite query with DataTable's background loader."""

import sqlite3
from collections.abc import Iterator
from contextlib import closing

from PySide6.QtWidgets import QApplication, QPushButton, QVBoxLayout, QWidget

from qtdatatable import Column, DataTable, RowData, iter_rows_from_cursor


def fetch_jobs() -> Iterator[RowData]:
    with closing(sqlite3.connect(":memory:")) as connection:
        with closing(
            connection.execute(
                "SELECT 42 AS job_id, 'Afon' AS customer, 'Pending' AS status "
                "UNION ALL SELECT 43, 'Meridian', 'Completed'"
            )
        ) as cursor:
            yield from iter_rows_from_cursor(cursor)


class JobRegister(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.table = DataTable(
            self,
            columns=[
                Column("customer").title("Customer").primary().stretch(),
                Column("status").title("Status").badge(),
            ],
            row_key="job_id",
            accessible_name="Job register",
            loading_overlay=True,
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
        self.table.load_async(
            fetch_jobs,
            incremental=True,
            batch_size=1000,
            on_complete=lambda n: self.setWindowTitle(f"{n} jobs"),
        )


def main() -> None:
    app = QApplication([])
    window = JobRegister()
    window.resize(550, 310)
    window.show()
    window.load()
    app.exec()


if __name__ == "__main__":
    main()
