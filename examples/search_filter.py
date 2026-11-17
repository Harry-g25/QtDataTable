from PySide6.QtWidgets import QApplication

from qtdatatable import DataTable

if __name__ == "__main__":
    app = QApplication([])
    table = DataTable(
        columns=[{"key": "Customer", "stretch": True}, "Region", "Status"],
        data=[
            ["Northfield Engineering", "Wales", "Open"],
            ["Afon Electrical", "Wales", "Closed"],
            ["Southbank Services", "England", "Open"],
        ],
        filterable=True,
    )
    table.set_filter("Status", "Open")
    table.setWindowTitle("Search and filter customers")
    table.resize(660, 320)
    table.show()
    raise SystemExit(app.exec())
