"""Select matching jobs and update them together, even after sorting or filtering."""

from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QVBoxLayout, QWidget

from qtdatatable import Column, DataTable

if __name__ == "__main__":
    app = QApplication([])
    window = QWidget()
    window.setWindowTitle("Job updates")
    layout = QVBoxLayout(window)
    table = DataTable(
        columns=[
            Column("id").title("Job").width(90),
            Column("customer").title("Customer").min_width(170).stretch(),
            Column("status").title("Status").min_width(120).stretch().badge(),
        ],
        row_key="id",
        data=[
            {"id": "J-42", "customer": "Afon", "status": "Pending"},
            {"id": "J-43", "customer": "Meridian", "status": "Completed"},
            {"id": "J-44", "customer": "Penarth", "status": "Pending"},
        ],
        selection_mode="multiple",
        show_row_count=True,
        movable_columns=True,
    )
    layout.addWidget(table)
    actions = QHBoxLayout()
    layout.addLayout(actions)
    pending = QPushButton("Select pending")
    complete = QPushButton("Mark completed")
    complete.setEnabled(False)
    reset = QPushButton("Reset columns")
    actions.addWidget(pending)
    actions.addWidget(complete)
    actions.addStretch()
    actions.addWidget(reset)

    def select_pending() -> None:
        ids = table.find_row_ids("status", "Pending", scope="visible")
        table.select_rows(ids)

    pending.clicked.connect(select_pending)
    table.selection_ids_changed.connect(lambda ids: complete.setEnabled(bool(ids)))
    complete.clicked.connect(lambda: table.update_selected_rows({"status": "Completed"}))
    reset.clicked.connect(table.reset_column_layout)
    window.resize(640, 330)
    window.show()
    raise SystemExit(app.exec())
