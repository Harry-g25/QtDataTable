from datetime import date
from decimal import Decimal

from PySide6.QtWidgets import QApplication

from qtdatatable import DataTable

COLUMNS = [
    {"key": "job", "title": "Job no.", "width": 105},
    {"key": "customer", "title": "Customer", "stretch": True, "min_width": 190},
    {"key": "status", "title": "Status", "type": "badge", "width": 134},
    {"key": "value", "title": "Job value", "type": "currency", "width": 130},
    {"key": "due", "title": "Due date", "type": "date", "format": "%d %b %Y", "width": 135},
    {"key": "progress", "title": "Progress", "type": "percentage", "width": 92},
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
    table = DataTable(columns=COLUMNS, data=ROWS, row_key="job", alternating_rows=True)
    table.setWindowTitle("Job register")
    table.resize(920, 340)
    table.show()
    raise SystemExit(app.exec())
