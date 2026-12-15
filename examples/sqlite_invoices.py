"""Run a temporary invoice register. Save changes with a version check per record."""

import sqlite3
from contextlib import closing
from decimal import Decimal
from pathlib import Path
from tempfile import TemporaryDirectory

from PySide6.QtWidgets import QApplication, QFileDialog

from qtdatatable import Column, DataTable, RowId


def connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.execute("PRAGMA foreign_keys=ON")
    return db


def register(path: Path) -> DataTable:
    """Seed a fresh example database and display its invoices."""
    with closing(connect(path)) as db, db:
        db.executescript("""
            CREATE TABLE customer(id INTEGER PRIMARY KEY, name TEXT NOT NULL);
            CREATE TABLE invoice(id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES customer(id),
                                 amount TEXT NOT NULL, status TEXT NOT NULL, version INTEGER NOT NULL DEFAULT 1);
            INSERT INTO customer VALUES (1,'Afon Electrical'),(2,'Meridian Housing');
            INSERT INTO invoice VALUES (101,1,'1200.50','Due',1),(102,2,'50.00','Paid',1),(103,2,'350.25','Due',1);
        """)
        customers = dict(db.execute("SELECT id,name FROM customer"))
    table = DataTable.from_query(
        lambda: connect(path),
        "SELECT * FROM invoice ORDER BY id",
        row_key="id",
        exclude=["version"],
        overrides={
            "id": Column("id").title("Invoice").width(110),
            "customer_id": Column("customer_id")
            .title("Customer")
            .lookup(customers)
            .primary()
            .editable()
            .required()
            .stretch(),
            "amount": Column("amount")
            .title("Amount")
            .currency()
            .editable()
            .required()
            .minimum(Decimal("0.01"))
            .width(145),
            "status": Column("status")
            .title("Status")
            .badge()
            .choices(["Due", "Paid"])
            .editable()
            .required()
            .width(125),
        },
        converters={"amount": Decimal},
        show_row_count=True,
        selection_mode="multiple",
    )
    table.show_total("amount")
    table.setWindowTitle("Invoices")
    table.resize(780, 390)

    def export(ids: list[RowId]) -> None:
        file, _ = QFileDialog.getSaveFileName(
            table, "Export matching invoices", "invoices.csv", "CSV (*.csv)"
        )
        if file:
            table.export_csv(file, scope="visible")

    def commit(ids: list[RowId]) -> None:
        save(table, path)

    def discard(ids: list[RowId]) -> None:
        table.revert_changes()
        table.set_status()

    table.add_toolbar_action("Revert", discard)
    table.add_toolbar_action("Save", commit)
    table.add_toolbar_action("Export CSV", export)
    return table


def save(table: DataTable, path: Path) -> bool:
    """Commit the whole edit batch, keeping pending values on any error."""
    changes = table.get_changes()
    versions = {}
    current: RowId | None = None
    try:
        with closing(connect(path)) as db, db:
            for current, invoice in changes["updated"].items():
                version = changes["original"][current]["version"]
                cursor = db.execute(
                    """UPDATE invoice SET customer_id=?,amount=?,status=?,version=version+1
                       WHERE id=? AND version=?""",
                    (
                        invoice["customer_id"],
                        str(invoice["amount"]),
                        invoice["status"],
                        current,
                        version,
                    ),
                )
                if cursor.rowcount != 1:
                    raise ValueError(f"Invoice {current} changed elsewhere. Review before saving.")
                versions[current] = {"version": version + 1}
            for current, invoice in changes["inserted"].items():
                db.execute(
                    "INSERT INTO invoice(id,customer_id,amount,status) VALUES(?,?,?,?)",
                    (current, invoice["customer_id"], str(invoice["amount"]), invoice["status"]),
                )
                versions[current] = {"version": 1}
            for current, invoice in changes["deleted"].items():
                if (
                    db.execute(
                        "DELETE FROM invoice WHERE id=? AND version=?",
                        (current, invoice["version"]),
                    ).rowcount
                    != 1
                ):
                    raise ValueError(f"Invoice {current} changed elsewhere.")
    except (sqlite3.Error, ValueError) as error:
        table.set_status("error", message=str(error))
        if current is not None and table.has_row(current):
            table.set_row_error(current, str(error))
        return False
    table.update_rows(versions)
    table.accept_changes()
    table.set_status()
    return True


if __name__ == "__main__":
    app = QApplication([])
    with TemporaryDirectory() as folder:
        invoices = register(Path(folder) / "example.sqlite")
        invoices.show()
        raise SystemExit(app.exec())
