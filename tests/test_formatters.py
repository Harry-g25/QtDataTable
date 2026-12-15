from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QTableView

from qtdatatable import DataTable
from qtdatatable.columns import ColumnConfig
from qtdatatable.formatters import format_value


@pytest.mark.parametrize(
    ("kind", "raw", "options", "expected"),
    [
        ("text", "Alpha", {"format": ".3"}, "Alp"),
        ("integer", 12345, {}, "12,345"),
        ("integer", Decimal("1.1"), {}, "1.1"),
        ("number", 1.23456, {"format": ".3f"}, "1.235"),
        ("currency", Decimal("-1200.45"), {"currency_symbol": "$"}, "-$1,200.45"),
        ("percentage", Decimal("0.25"), {}, "25%"),
        ("percentage", 25, {"percentage_input": "points"}, "25%"),
        ("date", date(2026, 11, 17), {"format": "%d/%m/%Y"}, "17/11/2026"),
        ("datetime", datetime(2026, 11, 17, 10, 5), {}, "2026-11-17 10:05"),
        ("boolean", False, {}, "No"),
        ("boolean", True, {}, "Yes"),
        ("badge", "Completed", {}, "Completed"),
        ("currency", None, {}, ""),
        ("currency", "TBD", {}, "TBD"),
    ],
)
def test_cell_formats(kind, raw, options, expected):
    assert format_value(raw, ColumnConfig("value", type=kind, **options)) == expected


@pytest.mark.parametrize("tz", [None, timezone(timedelta(hours=5, minutes=30))])
def test_localised_datetime_preserves_wall_time(tz):
    column = ColumnConfig("value", type="datetime", locale_name="de_DE")
    raw = datetime(2026, 12, 14, 10, 5, tzinfo=tz)
    assert format_value(raw, column) == "14.12.26 10:05"


def test_invalid_format_is_rejected_before_painting(qtbot):
    with pytest.raises(ValueError, match="invalid number format"):
        DataTable(columns=[{"key": "value", "type": "number", "format": "invalid"}])
    with pytest.raises(ValueError, match="Invalid opaque badge colour"):
        DataTable(
            columns=[{"key": "value", "type": "badge", "badges": {"x": {"background": "??"}}}]
        )


def test_badge_is_painted_and_label_is_searchable(qtbot):
    table = DataTable(
        columns=[
            {
                "key": "status",
                "type": "badge",
                "width": 178,
                "badges": {
                    "queued": {
                        "label": "Awaiting approval",
                        "background": "#ffaa77",
                        "dark_background": "#4c5099",
                    }
                },
            }
        ],
        data=[["QUEUED"]],
        theme="light",
    )
    qtbot.addWidget(table)
    table.resize(310, 190)
    table.show()
    view = table.findChild(QTableView)
    index = view.model().index(0, 0)
    assert index.data(Qt.ItemDataRole.ToolTipRole) == "Awaiting approval"
    assert view.indexWidget(index) is None
    assert table.get_data() == [{"status": "QUEUED"}]
    table.search("approval")
    assert table.row_count(visible=True) == 1
    point = view.visualRect(index).topLeft()
    point.setX(point.x() + 12)
    point.setY(point.y() + 18)
    assert view.viewport().grab().toImage().pixelColor(point) == QColor("#ffaa77")
    table.set_theme("dark")
    assert view.viewport().grab().toImage().pixelColor(point) == QColor("#4c5099")
