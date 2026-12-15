"""Browse a temporary job database. The query applies to all pages."""

import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtWidgets import QApplication

from qtdatatable import Column, DataTable, PageController, PageRequest, SQLiteSource


def register(path: Path) -> tuple[DataTable, PageController]:
    def connect() -> sqlite3.Connection:
        return sqlite3.connect(path)

    with closing(connect()) as db, db:
        db.execute("CREATE TABLE jobs (id INTEGER PRIMARY KEY, customer TEXT, status TEXT)")
        db.executemany(
            "INSERT INTO jobs VALUES (?, ?, ?)",
            ((i, f"Customer {i:04}", "Pending" if i % 3 else "Completed") for i in range(1, 244)),
        )
    table = DataTable(
        columns=[
            Column("id").title("Job").width(90),
            Column("customer").title("Customer").primary().stretch(),
            Column("status").title("Status").badge().width(160),
        ],
        row_key="id",
        ribbon=["columns"],
        sortable=False,
        column_menu=False,
        loading_overlay=True,
    )
    source = SQLiteSource(
        connect, "jobs", {k: k for k in ("id", "customer", "status")}, row_key="id"
    )
    pages = PageController(table, source, page_size=10)
    pages.show_pagination([10, 25, 50])

    def query(text: str) -> None:
        pages.load(PageRequest(search=text, size=pages.request.size))

    table.add_toolbar_action("All jobs", lambda ids: query(""))
    table.add_toolbar_action("Pending", lambda ids: query("Pending"))
    table.setWindowTitle("Job history")
    table.resize(710, 565)
    pages.go_to(0)
    return table, pages


if __name__ == "__main__":
    app = QApplication([])
    with TemporaryDirectory() as folder:
        jobs, controller = register(Path(folder) / "jobs.sqlite")
        jobs.show()
        raise SystemExit(app.exec())
