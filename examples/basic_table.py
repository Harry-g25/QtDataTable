from PySide6.QtWidgets import QApplication

from qtdatatable import DataTable

if __name__ == "__main__":
    app = QApplication([])
    table = DataTable(
        columns=["Name", "Age", "Status"],
        stretch_columns=True,
        data=[
            ["Alice", 30, "Active"],
            ["Bob", 25, "Pending"],
        ],
    )
    table.setWindowTitle("QtDataTable")
    table.resize(540, 280)
    table.show()
    raise SystemExit(app.exec())
