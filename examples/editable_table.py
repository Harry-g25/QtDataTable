from decimal import Decimal

from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from qtdatatable import ColumnConfig, DataTable


def validate_price(price: Decimal | None) -> str | None:
    return "Enter a price of zero or more" if price is not None and price < 0 else None


if __name__ == "__main__":
    app = QApplication([])
    window = QWidget()
    window.setWindowTitle("Editable quote lines")
    layout = QVBoxLayout(window)
    message = QLabel("Double-click a cell or press F2 to edit.")
    layout.addWidget(message)
    table = DataTable(
        window,
        columns=[
            {"key": "sku", "title": "SKU", "editable": False},
            {"key": "description", "title": "Description", "stretch": True},
            ColumnConfig("price", title="Unit price", type="currency", validator=validate_price),
            {"key": "approved", "title": "Approved", "type": "boolean"},
        ],
        data=[
            {
                "sku": "BR-04",
                "description": "Steel bracket",
                "price": Decimal("4.50"),
                "approved": True,
            },
            {
                "sku": "FT-18",
                "description": "Fixings pack",
                "price": Decimal("12.80"),
                "approved": False,
            },
        ],
        row_key="sku",
        editable=True,
    )
    table.data_changed.connect(
        lambda sku, key, old, new: message.setText(f"{sku} · {key} changed from {old} to {new}")
    )
    layout.addWidget(table)
    window.resize(720, 320)
    window.show()
    raise SystemExit(app.exec())
