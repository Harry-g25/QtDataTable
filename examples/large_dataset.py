from random import Random

from PySide6.QtWidgets import QApplication

from qtdatatable import DataTable

if __name__ == "__main__":
    app = QApplication([])
    random = Random(2026)
    statuses = ("Completed", "In Progress", "Pending", "Failed", "Cancelled")
    table = DataTable(
        columns=[
            {"key": "job", "title": "Job no.", "type": "integer", "width": 108},
            {"key": "customer", "title": "Customer", "stretch": True},
            {"key": "status", "title": "Status", "type": "badge", "width": 140},
            {"key": "hours", "title": "Hours", "type": "number", "format": ".1f", "width": 110},
        ],
        data=(
            {
                "job": row + 1,
                "customer": f"Customer {row % 2000 + 1:04}",
                "status": statuses[row % len(statuses)],
                "hours": random.randint(0, 18000) / 10,
            }
            for row in range(50_000)
        ),
        row_key="job",
        filterable=True,
        alternating_rows=True,
    )
    table.setWindowTitle("50,000 jobs")
    table.resize(720, 420)
    table.show()
    raise SystemExit(app.exec())
