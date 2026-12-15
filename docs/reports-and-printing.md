# Reports and printing

Suppose a team needs an outstanding-balance report, a selected subtotal
and a CSV that another application can read. Those outputs use different
row scopes. Run the blocks with a `QApplication` in a scratch directory.
They write sample reports there.

## Decide what the number means

```python
from decimal import Decimal

from qtdatatable import Column, DataTable

report = DataTable(
    columns=[
        Column("office").title("Office"),
        Column("paid").title("Paid").boolean(),
        Column("amount").title("Amount").currency(),
        Column("id").hide(),
    ],
    data=[
        dict(id=11, office="North", paid=False, amount=Decimal("18.50")),
        dict(id=12, office="North", paid=True, amount=Decimal("20.00")),
        dict(id=13, office="South", paid=False, amount=Decimal("10.00")),
        dict(id=14, office="South", paid=False, amount=None),
    ],
    row_key="id",
    selection_mode="multiple",
    show_row_count=True,
)
report.set_filter("paid", False)
report.sort_by("amount", ascending=False)
report.select_rows([11])
report.show_total("amount", scope="selected")
assert report.aggregate("amount", scope="all") == Decimal("48.50")
assert report.aggregate("amount") == Decimal("28.50")
assert report.aggregate("amount", scope="selected") == Decimal("18.50")
assert report.aggregate("amount", "average") == Decimal("14.25")
assert report.aggregate("amount", "count") == 2
assert report.row_count(visible=True) == 3
```

`count` counts non-null cells. Three matching invoices have two known
amounts. `sum` and `average` use finite numbers, excluding booleans.
They return decimal values. With no usable values the sum is zero and
the average is `None`. The footer follows its chosen scope as selection
and matching rows change. `show_total(None)` removes the footer sum.

## Inspect subtotals

```python
report.group_by("office", subtotal="amount")
report.show_total("amount", scope="matching")
```

The grouping panel shows North with one matching job and South with
two. Expand a group and activate a detail to select the source record.
For a large group, activate **Show more…** to load the next 200 details.
Expanding or collapsing does not change the underlying result. Use
`group_by(None)` to hide the panel.

On a paged table, local aggregates cover the loaded page. Request global
sums with `PageRequest(totals=("amount",))` and read `page.totals["amount"]`
from `page_changed`. Check your provider's numeric type and empty-set
behaviour when displaying global totals.

## Compare a PDF and a data file

```python
from pathlib import Path

report.export_pdf("outstanding.pdf")
report.export_csv("outstanding.csv", scope="visible", include_hidden=True)
assert Path("outstanding.pdf").read_bytes().startswith(b"%PDF")
assert (
    Path("outstanding.csv").read_text(encoding="utf-8").splitlines()[0] == "Office,Paid,Amount,id"
)
```

The PDF prints the three matching records in their current display order.
It uses formatted text, visible columns and repeated headings. Group panels,
footer totals, action behaviour and painted progress bars are outside
the printed table. For a document that includes a summary, calculate the
totals explicitly and add them in your own report layout.

The CSV uses raw values in definition order and includes the hidden
identifier because the call requested it. File exports default to all
rows, while printing defaults to visible rows. Selecting one invoice does
not restrict either call. For a selection-only report, capture
`get_selected_rows()` and use those records as the input to a separate
report table.

## Set page orientation or show a printer dialog

```python
from PySide6.QtGui import QPageLayout, QPageSize
from PySide6.QtPrintSupport import QPrintDialog, QPrinter

printer = QPrinter(QPrinter.PrinterMode.HighResolution)
printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
printer.setOutputFileName("outstanding-wide.pdf")
printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
printer.setPageOrientation(QPageLayout.Orientation.Landscape)
report.print_table(printer, scope="visible")


def print_with_dialog():
    device = QPrinter(QPrinter.PrinterMode.HighResolution)
    dialog = QPrintDialog(device, report)
    if dialog.exec() == QPrintDialog.DialogCode.Accepted:
        report.print_table(device)
```

Connect the function to a button when physical printing is available.
The dialog runs only when called. Set the output file and page options
before printing. Test long headings, large fonts and multi-page output on
the target device. Report creation builds the formatted document in
memory on the GUI thread.

## Hand a stable snapshot to a worker

```python
snapshot = report.get_export_snapshot(scope="visible")
report.clear_filters()
assert len(snapshot.rows) == 3 and report.row_count() == 4
snapshot.write_csv("reviewed.csv")
```

Capture on the GUI thread. Once captured, the snapshot owns the headings
and copied cells. Passing `snapshot.write_csv` or `snapshot.write_excel`
to a worker lets the table continue changing while those records are
written. For cancellation pass `cancelled=event.is_set`. A cancelled
write raises `CancelledError` and preserves an existing destination if
cancelled before replacement. For reports larger than memory, see
[streaming matching records](files-and-export.md#stream-a-report).
