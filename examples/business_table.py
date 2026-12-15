from datetime import date
from decimal import Decimal

from PySide6.QtWidgets import QApplication

from qtdatatable import Column, DataTable

COLUMNS = [
    Column("job").title("Job no.").width(105),
    Column("customer").title("Customer").primary().stretch().min_width(190),
    Column("status")
    .title("Status")
    .badge()
    .choices(["Completed", "In Progress", "Pending", "Failed", "Cancelled"])
    .editable()
    .width(160),
    Column("value").title("Job value").currency().width(145),
    Column("due").title("Due date").date("%d %b %Y").width(145),
    Column("progress").title("Progress").progress().width(165),
]

ROWS = [
    {
        "job": job,
        "customer": customer,
        "status": status,
        "value": Decimal(value),
        "due": date(2026, 11, day),
        "progress": Decimal(progress),
    }
    for job, customer, status, value, day, progress in [
        ("J-1024", "Afon Electrical", "Completed", "9875.00", 16, "1"),
        ("J-1025", "Northfield Engineering", "In Progress", "14520.50", 23, ".65"),
        ("J-1026", "Meridian Housing", "Pending", "2180.00", 26, "0"),
        ("J-1027", "Penarth Facilities", "Failed", "3600.00", 25, ".2"),
        ("J-1028", "Cwm Valley Construction", "Cancelled", "11675.25", 30, "0"),
    ]
]

if __name__ == "__main__":
    app = QApplication([])
    table = DataTable(
        columns=COLUMNS,
        data=ROWS,
        row_key="job",
        show_row_count=True,
        ribbon=["search", "filters", "columns"],
    )
    table.setWindowTitle("Job register")
    table.resize(1060, 410)
    table.sort_by("due")
    table.show_total("value")
    table.show()
    raise SystemExit(app.exec())
