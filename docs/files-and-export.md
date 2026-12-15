# Files and export

A stock supplier sends a CSV with different headings from your application.
This guide maps the incoming fields, reports errors and exports a reviewed
subset. Run [the spreadsheet example](../examples/spreadsheet.py) for a
file picker that accepts both CSV and XLSX.

## Map incoming fields

Save this as `delivery.csv` in UTF-8.

```text
Stock code,Description,Count,Warehouse
P101,Bearing,14,North
P102,Seal,6,South
```

```python
from qtdatatable import Column, DataTable, ImportValidationError

delivery = DataTable(
    columns=[
        Column("sku").title("SKU"),
        Column("part").title("Part").editable().required(),
        Column("qty").title("Quantity").integer().minimum(0).required().editable(),
    ],
    row_key="sku",
    show_changes=True,
)
fields = {"Stock code": "sku", "Description": "part", "Count": "qty"}
try:
    ids = delivery.import_csv("delivery.csv", mapping=fields)
except ImportValidationError as error:
    for issue in error.errors:
        print(issue)
else:
    assert ids == ["P101", "P102"]
```

Map **file heading to field key**. An explicit mapping ignores other
fields, including Warehouse in this file. Without a mapping, a heading
matches a column key or a unique title. A hidden ID can be a metadata key.
Include it in the input whenever `row_key` is configured. Use an integer
column for numeric IDs or a text column to retain leading zeros.

The first row must contain unique nonblank headings. Completely empty
rows are skipped. Empty cells become `None`. Input dates use ISO format
and numbers use a decimal point. Set `delimiter=";"` for a semicolon file.
Computed fields are derived locally. A malformed heading raises
`ValueError`. For a bad cell, the row diagnostic includes the file row
number with the heading counted as row 1. Change the second Count to
`-1` and retry on an empty table to see the failure. No rows are inserted
if validation fails. Invalid CSV syntax also raises `ImportValidationError`
and reports the physical line where parsing stopped. For a quoted field
spanning several lines, this can differ from its record number. Fix the
file and retry the whole append.

Successful imports are pending insertions. Save them before calling
`accept_changes()`, or use `revert_changes()` to discard all pending work.
Imports are synchronous and hold the prepared records in memory. For
large feeds use a worker loader with your own file parser and validation.

## Read Excel workbooks

Install `python -m pip install -e ".[excel]"` in the checkout. Use a
workbook with the same headers as the CSV. Choose a sheet by its exact name.

```python
ids = delivery.import_excel("next-delivery.xlsx", sheet="Stock", mapping=fields)
```

The active sheet is used if you omit `sheet`. Only literal cells are
accepted. Replace formulas and Excel error cells with values before
importing. Reusing an existing SKU rejects the batch. File errors, missing
sheets and unavailable optional dependencies propagate to the caller.

## Choose the right output

| Operation | Rows | Fields and formatting |
| --- | --- | --- |
| `export_csv`, `export_excel` | All in source order or visible in display order | Configured columns in definition order, raw values, hidden fields optional |
| `copy_selected_rows` | Selected rows in display order | Visual order, formatted by default |
| `copy_selected_cells` | Selected visible cells | Visual order, formatted by default |
| `print_table`, `export_pdf` | Visible by default, or all | Visible columns in visual order with formatted values and repeating headers |
| `PageController.export_csv` | Page, selected rows or all matching pages | Visible columns in visual order, raw values |

```python
delivery.set_range_filter("qty", minimum=10)
delivery.export_csv("large-orders.csv", scope="visible")
delivery.export_excel("all-orders.xlsx")
delivery.export_pdf("review.pdf")
```

The CSV contains only P101. The workbook contains both SKUs. For an
Excel user who needs literal text, the workbook writer explicitly stores
strings as text. CSV preserves the raw strings and leaves interpretation
to the receiving application. Excel applies its own precision to numeric
cells. Timezone-aware datetimes are written as ISO strings in XLSX.

## Stream a report

```python
def report_done(error):
    if error is None:
        print("Report complete")
    else:
        print("Report stopped", error)


pages.export_progress.connect(lambda n: print("Written", n))
pages.export_finished.connect(report_done)
pages.export_csv("matching.csv", scope="matching")
```

Use the controller from [the paging guide](data-sources-and-workers.md#page-a-large-query).
`"matching"` starts at page zero of the committed source query and ignores
local table filters. A fresh controller with no requests exports all rows.
If the first request includes search or filters, wait for `page_changed`
before enabling the report. While that request is pending or after it
fails or is cancelled, a matching export raises `ValueError` until a page
loads successfully. Later failures preserve the last displayed query.

The report streams raw fields supplied by the provider. Have
the provider return calculated columns when they are required in this
report. `"page"` and `"selected"` capture current in-memory records including
edits. Call `cancel_export()` to request cancellation. An existing CSV
survives an incomplete page, changing count, exception or cancellation
before replacement. Each controller runs one export at a time.
