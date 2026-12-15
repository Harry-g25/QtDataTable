# QtDataTable 2.0

QtDataTable is a reusable PySide6 widget for displaying and editing business
data. Pass column definitions and rows to get a table with sorting, search,
selection and optional filters. QtDataTable handles the Qt model, proxy and
delegate internally.

[All guides](https://harry-g25.github.io/QtDataTable/#all-guides) · [API reference](https://harry-g25.github.io/QtDataTable/#api-reference) · [Migration from 1.0](https://harry-g25.github.io/QtDataTable/#migration) · [Troubleshooting](https://harry-g25.github.io/QtDataTable/#troubleshooting)

![Job register filtering customers, sorting balances and switching themes](https://harry-g25.github.io/QtDataTable/assets/register.gif)

[Light screenshot](https://harry-g25.github.io/QtDataTable/assets/register-light.png) · [Dark screenshot](https://harry-g25.github.io/QtDataTable/assets/register-dark.png)

## Install

Use Python 3.11 or newer in a virtual environment. QtDataTable installs
PySide6 Essentials as a dependency.

```powershell
python -m pip install "QtDataTable>=2.0,<3"
```

For XLSX import and export, install `QtDataTable[excel]`. The optional
`frames` extra adds pandas and Polars. To run the bundled examples from
a source checkout, use the following commands from the project root.

```sh
python -m pip install -e ".[excel]"
python examples/business_table.py
```

Read the [searchable manual](https://harry-g25.github.io/QtDataTable/) or
open `docs/index.html` locally. Press **/** to find a method or topic.
The [API index](https://harry-g25.github.io/QtDataTable/#api-index) contains
direct links to signatures. The examples section includes complete source files.

## Quick start

```python
from PySide6.QtWidgets import QApplication
from qtdatatable import Column, DataTable

app = QApplication([])
table = DataTable(
    columns=[Column("Name").width(220), Column("Age").integer()],
    data=[["Alice", 30], ["Bob", 25]],
    editable=True,
)
table.resize(480, 260)
table.show()
app.exec()
```

In an existing app, pass the parent widget to `DataTable(parent, ...)` and add
the table to the parent's layout. Reuse your application's `QApplication`.

## Choose a workflow

| I want to… | Guide | Run from the checkout |
| --- | --- | --- |
| Sort, filter and summarise business records | [Working with records](https://harry-g25.github.io/QtDataTable/#working-with-records) | `python examples/business_table.py` |
| Select cells, paste, replace text and undo edits | [Editing workflows](https://harry-g25.github.io/QtDataTable/#editing-workflows) | `python examples/spreadsheet.py` |
| Map CSV and Excel fields into a table | [Files and export](https://harry-g25.github.io/QtDataTable/#files-and-export) | `python examples/spreadsheet.py` |
| Query a database and save with version checks | [SQL and saving](https://harry-g25.github.io/QtDataTable/#sql-and-saving) | `python examples/sqlite_invoices.py` |
| Load and refresh JSON records from an API | [Load records from HTTP APIs](https://harry-g25.github.io/QtDataTable/#http-apis) | `python examples/api_table.py` |
| Browse a large result without loading all rows | [Paging](https://harry-g25.github.io/QtDataTable/#page-a-large-query) | `python examples/pagination.py` |
| Customise appearance and controls | [Customisation](https://harry-g25.github.io/QtDataTable/#customisation) | `python examples/theme_showcase.py` |

## Configure the ribbon

Search, Filters and Columns appear by default. Supply an ordered subset with
`ribbon=["search", "columns"]`, or use `ribbon=[]` for an embedded table.
Call `table.set_ribbon(...)`, `table.add_ribbon_item("filters")` or
`table.remove_ribbon_item("search")` while the widget is open. Hiding a control
keeps its applied values. The application sets the theme and spacing through
`ThemeConfig(mode="system", density="compact")`.

## Fill the available width

Use `stretch_columns=True` to share spare space across all columns without
a fixed width. For finer control, choose which columns grow and set minimums.

```python
from qtdatatable import Column

table = DataTable(
    columns=[
        Column("id").title("Job").width(90),
        Column("customer").title("Customer").stretch().min_width(180),
        Column("status").title("Status").stretch().min_width(110).badge(),
    ],
    row_key="id",
)
```

The table scrolls horizontally when the minimums no longer fit. At runtime,
use `table.set_column_stretch("customer")`, `table.set_stretch_columns()` or
`table.reset_column_layout()`. Right-click a header for sizing and reset actions.

## Work with records

Use dictionary rows when the data has stable keys. Column titles are independent
of those keys, and a record can carry extra fields such as a job ID.

```python
from decimal import Decimal

table = DataTable(
    columns=[
        {"key": "customer", "title": "Customer", "stretch": True},
        {"key": "status", "title": "Status", "type": "badge"},
        {"key": "value", "title": "Job value", "type": "currency"},
    ],
    data=[{"job": "J-42", "customer": "Afon", "status": "Pending", "value": Decimal("12.50")}],
    row_key="job",
    selection_mode="multiple",
    filterable=True,
    alternating_rows=True,
)

job_id = table.add_row({"job": "J-43", "customer": "Meridian", "status": "Pending"})
table.update_rows({job_id: {"status": "Completed"}})
table.search("meridian")
table.set_filter("status", "Completed")
table.sort_by("value", ascending=False)
table.select_row(job_id)
job = table.get_row(job_id)
table.row_double_clicked.connect(lambda ident, row: print(ident, row["customer"]))
```

`get_data()` returns independent dictionaries in source order.
`get_data("visible")` returns matching rows in display order. Call
`set_data(rows)` to replace the dataset and `delete_row(job_id)` to remove one
record. Use `get_row_ids()` to enumerate IDs, including IDs generated by
the table, and `delete_rows(ids)` to remove a batch.

### Work with cells and selections

```python
table.clear_search_and_filters()
table.set_cell("J-42", "value", Decimal("35.00"))
print(table.get_cell("J-42", "value", formatted=True))  # £35.00
values = table.get_column_values("value", "visible")

pending = table.find_row_ids("status", "Pending", scope="visible")
table.select_rows(pending)
table.update_selected_rows({"status": "In Progress"})
```

Cell and column reads skip unrelated fields. Looking up matching IDs leaves
the current search, filters and sort intact.

### Edit a spreadsheet

```python
from PySide6.QtCore import QSettings

sheet = DataTable(
    columns=[Column("part").editable().required(), Column("bin").editable()],
    data=[["Bearing", "A"], ["Seal", "B"]],
    selection_mode="cells",
    show_changes=True,
)
sheet.bind_settings(QSettings("ExampleCo", "Stock"), "sheet/view-v1")
sheet.set_shortcut("replace", "Ctrl+H")
sheet.changes_changed.connect(lambda count: print(count, "unsaved rows"))
sheet.select_cells(1, "bin", 2, "bin")
sheet.paste("Rack A\nRack B")
sheet.replace_text("Rack", "Shelf", all_matches=True)
sheet.undo()
```

Use `import_csv()` or `import_excel()` to append validated records. The
[import guide](https://harry-g25.github.io/QtDataTable/#files-and-export) explains heading mapping and
row diagnostics. `bind_settings()` stores applied search, filters, sort
and column layout. Your application owns data storage.

## Refresh and save

Load JSON in the background with `table.load_api(url, rows_path="data.items")`.
Leave out `rows_path` for a top-level array of records. Use `map_row` to
rename or convert fields, and `table.refresh()` to repeat the request.
For a paginated endpoint, call `table.load_paged_api(url)` to fetch pages
on demand and show navigation. Customise request parameters or hide the
controls when the host application supplies its own.
See the [API walkthrough](https://harry-g25.github.io/QtDataTable/#http-apis).

Use `table.sync_rows(records, remove_missing=True)` to reconcile a complete
snapshot by `row_key`. For a partial refresh omit `remove_missing`. Background
loads keep newer local changes by default. Set `conflict_policy="report"`
to receive a `LoadConflictError` through `on_error`.

```python
# connect is the application's connection factory.
table.load_sql(connect, "SELECT * FROM jobs WHERE office = ?", ("Cardiff",))


def on_save_clicked():
    pending = table.get_changes()
    save_in_transaction(pending)
    table.accept_changes()
```

Call `accept_changes()` after commit or `revert_changes()` to discard pending
edits. The [SQLite register](https://harry-g25.github.io/QtDataTable/#sqlite-invoices) demonstrates version
checks, rollback, validation, foreign keys and CSV export. For large queries
see [page requests and exports](https://harry-g25.github.io/QtDataTable/#query-backed-tables).

## Features and examples

- Click a sortable header to change its sort direction. Use Ctrl or Shift for
  multi-row selection when `selection_mode="multiple"`. Press Alt+Down for
  table actions or Ctrl+Shift+C to copy selected rows.
- Search matches raw text and formatted cell text, ignoring case. Clear a
  column filter with `set_filter(key, None)`. Pass `mode="contains"` for
  substring filtering, or use `set_null_filter()` and `set_range_filter()`
  for explicit predicates.
- Use native Python values with the `text`, `integer`, `number`, `currency`,
  `percentage`, `date`, `datetime`, `boolean` and `badge` types. Currency uses
  major units. Percentages use fractions by default, so `0.25` displays as
  `25%`. Set `percentage_input="points"` to store `25` for `25%`.
- Set `editable=True` and double-click a cell or press F2 or Return to edit. Connect
  `data_changed` to receive the row ID, field key, old and new values. Invalid
  input remains available for correction.
- Use `export_csv("jobs.csv", scope="visible")` for the current view.
  `export_excel()` requires the `excel` extra.
- Set `theme="light"`, `"dark"`, `"auto"` or `"system"`, or pass a
  `ThemeConfig` for custom colours, fonts and density.

Run any example from the checkout after installing the package.

| Example | Demonstrates |
| --- | --- |
| `python examples/basic_table.py` | A table using positional rows |
| `python examples/selection_helpers.py` | Stretching columns and updating a selection by ID |
| `python examples/sqlite_invoices.py` | Editing, filtering, saving and exporting invoices |
| `python examples/business_table.py` | A job register with badges, value, due date and progress |
| `python examples/search_filter.py` | Combined search and column filters |
| `python examples/editable_table.py` | Validated edits and feedback |
| `python examples/spreadsheet.py` | Cell selections, import, replacement and stored views |
| `python examples/pagination.py` | Querying a job history a page at a time |
| `python examples/theme_showcase.py` | Switching themes at runtime |
| `python examples/large_dataset.py` | Browsing 50,000 records |
| `python examples/worker_fetch.py` | Background fetching, cancellation and stale-result handling |

## Troubleshooting

See [diagnostics by symptom](https://harry-g25.github.io/QtDataTable/#troubleshooting) and the
[upgrade checklist](https://harry-g25.github.io/QtDataTable/#migration).

- If you see “Must construct a QApplication before a QWidget,” create
  `QApplication` before the table and retain it for the application's lifetime.
- If values sort alphabetically, check their Python types. Pass `10` and `2`
  for numeric ordering. Convert numbers and dates from file or database strings
  before passing them to the table.
- If a row disappears after an edit, check the active search and column
  filters. Use `get_data()` to inspect all records.
- If an edit is unavailable, check the table and column `editable` settings.
  A configured row-key field is read-only in the UI.

[Getting started](https://harry-g25.github.io/QtDataTable/#getting-started) ·
[API reference](https://harry-g25.github.io/QtDataTable/#api-reference) ·
[Customisation](https://harry-g25.github.io/QtDataTable/#customisation) ·
[Architecture](https://harry-g25.github.io/QtDataTable/#architecture) ·
[Benchmarks](https://harry-g25.github.io/QtDataTable/#benchmarks) ·
[Publishing](https://harry-g25.github.io/QtDataTable/#publishing)

QtDataTable is MIT-licensed. PySide6 has its own distribution terms.
[QtDataTable licence](https://github.com/Harry-g25/QtDataTable/blob/master/LICENSE) ·
[Qt for Python licensing](https://doc.qt.io/qtforpython-6/commercial/index.html)
