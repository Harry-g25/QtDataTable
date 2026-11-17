import csv
from concurrent.futures import CancelledError, ThreadPoolExecutor
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from qtdatatable import DataTable, ExportSnapshot


def test_csv_exports_raw_values_and_requested_scope(qtbot, tmp_path):
    table = DataTable(
        columns=[
            {"key": "name", "title": "Customer"},
            {"key": "price", "type": "currency"},
            {"key": "hidden", "visible": False},
        ],
        data=[
            ["Afon, Cymru", Decimal("1.25"), 1],
            ['Client "B"\nCwm', Decimal("10.50"), 2],
            ["Other", None, 3],
        ],
    )
    qtbot.addWidget(table)
    table.sort_by("price", ascending=False)
    table.set_filter("name", "c", mode="contains")
    output = tmp_path / "export.csv"
    table.export_csv(output, scope="visible")
    with output.open(encoding="utf-8", newline="") as handle:
        assert list(csv.reader(handle)) == [
            ["Customer", "price"],
            ['Client "B"\nCwm', "10.50"],
            ["Afon, Cymru", "1.25"],
        ]
    table.export_csv(output, include_hidden=True)
    with output.open(encoding="utf-8", newline="") as handle:
        assert list(csv.reader(handle))[-1] == ["Other", "", "3"]
    with pytest.raises(ValueError, match="scope"):
        table.export_csv(output, scope="invalid")


def test_excel_export_uses_literal_text_and_handles_aware_dates(qtbot, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    table = DataTable(
        columns=["name", "number", {"key": "date", "type": "datetime"}],
        data=[["=A1", Decimal("1.25"), datetime(2026, 11, 17, tzinfo=UTC)]],
    )
    qtbot.addWidget(table)
    output = tmp_path / "export.xlsx"
    table.export_excel(output)
    workbook = openpyxl.load_workbook(output, read_only=True)
    try:
        assert list(workbook.active.values)[1] == ("=A1", 1.25, "2026-11-17T00:00:00+00:00")
        assert workbook.active["A2"].data_type == "s"
    finally:
        workbook.close()


@pytest.mark.parametrize("suffix", ["csv", "xlsx"])
def test_worker_export_snapshot_is_owned_and_cancellation_is_atomic(qtbot, tmp_path, suffix):
    if suffix == "xlsx":
        pytest.importorskip("openpyxl")
    table = DataTable(columns=["name", {"key": "private", "visible": False}], data=[["A", "note"]])
    qtbot.addWidget(table)
    snapshot = table.get_export_snapshot()
    assert snapshot == ExportSnapshot(("name",), (("A",),))
    table.update_row(1, {"name": "B"})

    destination = tmp_path / f"report.{suffix}"
    destination.write_bytes(b"previous")
    checks = iter((False, True))
    write = snapshot.write_csv if suffix == "csv" else snapshot.write_excel
    with ThreadPoolExecutor() as worker:
        with pytest.raises(CancelledError):
            worker.submit(write, destination, cancelled=lambda: next(checks)).result()
        assert destination.read_bytes() == b"previous"
        assert list(tmp_path.iterdir()) == [destination]
        worker.submit(write, destination).result()
    if suffix == "csv":
        assert destination.read_text(encoding="utf-8").splitlines() == ["name", "A"]
    else:
        from openpyxl import load_workbook

        workbook = load_workbook(destination, read_only=True)
        try:
            assert list(workbook.active.values) == [("name",), ("A",)]
        finally:
            workbook.close()
