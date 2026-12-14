# Getting started

Install from the project directory using a virtual environment. On Windows,
PowerShell can run the environment's Python directly.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,excel]"
.\.venv\Scripts\python.exe examples/business_table.py
```

On macOS and Linux, use `.venv/bin/python` for the last two commands.

Create a `QApplication` before constructing widgets. If your app already has
one, place a `DataTable` in an existing layout.

```python
layout.addWidget(
    DataTable(
        parent,
        columns=["Customer", "City"],
        stretch_columns=True,
        data=[
            ["Afon", "Cardiff"],
            ["Meridian", "Swansea"],
        ],
    )
)
```

For an empty table, specify the columns and omit `data`. Headings appear and
you can insert rows later. Use a dictionary with a stable ID when connecting a
selection to a detail form.

```python
table = DataTable(columns=["customer", "city"], row_key="id")
ident = table.add_row({"id": "job-42", "customer": "Afon", "city": "Cardiff"})
table.row_clicked.connect(lambda row_id, record: print(row_id, record["city"]))
table.select_row(ident)
table.set_cell(ident, "city", "Swansea")
city = table.get_cell(ident, "city")
record = table.get_row(ident)
```

One record can have three different coordinates. The **row ID** identifies the
record for updates and callbacks. Its **source position** is its order in
`get_data()`. Its **displayed position** changes as you sort or filter. Use
`get_data("visible")` to read the displayed order. Row numbers, if enabled,
count from 1 in that current view.

Use `table.get_column_values("city", "visible")` to populate a list from the
current results. For a bulk action, set `selection_mode="multiple"` and pass
the IDs from `find_row_ids()` to `select_rows()`. The
[selection example](../examples/selection_helpers.py) demonstrates the full workflow.

## Load data from a worker

Call `table.load_async(fetch_jobs)` from the GUI thread. `DataTable` runs the
query and consumes its results on a worker, then validates and displays the rows
on the GUI thread. Open and close database resources inside the loader.

```python
import sqlite3
from contextlib import closing

from qtdatatable import Column, DataTable, TableColumn, rows_from_cursor

table = DataTable(
    columns=[
        TableColumn(key="customer", title="Customer", width=220),
        Column("status").title("Status").badge(),
    ],
    row_key="job_id",
)


def fetch_jobs():
    with closing(sqlite3.connect("jobs.db")) as connection:
        with closing(connection.execute("SELECT job_id, customer, status FROM jobs")) as cursor:
            return rows_from_cursor(cursor)


table.load_async(fetch_jobs)
cancel_button.clicked.connect(table.cancel_load)
```

Use unique result names or aliases in the query. Keep the ID in the result if
you specify `row_key`. Loading and errors appear in the footer. Current rows stay
visible on failure unless you pass `clear_on_error=True`. A newer request or
an explicit `set_data()` or `clear()` supersedes the current request. Cancelling
discards the result immediately. A blocking database call may run until its
driver returns. See the [runnable SQLite example](../examples/worker_fetch.py).

### Migrate from CTkDataTable

Replace the Tk widget and add a `DataTable` to your Qt layout. Keep the
zero-argument loader and familiar column builder calls.

```python
from qtdatatable import Column, DataTable

table = DataTable(
    columns=[Column("customer").title("Customer").width(220).text()],
    row_key="job_id",
)
layout.addWidget(table)
table.load_async(fetch_jobs)
```

`on_success` continues to receive a list of row dictionaries and `on_error`
receives the exception. Use native Python values and QtDataTable format
specifiers when migrating typed columns. See the [column helper options](api-reference.md#column-helpers).

## Prepare pandas records

For a pandas source, normalise missing values and common numpy scalar types
before passing the records to the table. Use unique string column keys that
match the configured columns.

```python
from typing import Any

import numpy as np
import pandas as pd


def as_table_value(value: Any) -> Any:
    if isinstance(value, (pd.Timestamp, np.datetime64)):
        return pd.Timestamp(value).to_pydatetime()
    if isinstance(value, np.generic):
        return value.item()
    return value


objects = frame.astype(object)
records = [
    {key: as_table_value(value) for key, value in row.items()}
    for row in objects.where(objects.notna(), None).to_dict("records")
]
```

## Write a file from a worker

Capture a snapshot on the GUI thread, then pass ownership of that snapshot to
your worker. Snapshot preparation still copies the selected export scope in
memory. For a large database export, query and stream it separately in the worker.

```python
from threading import Event

cancel_export = Event()
snapshot = table.get_export_snapshot(scope="visible")
future = pool.submit(snapshot.write_csv, "jobs.csv", cancelled=cancel_export.is_set)
```

Connect a Cancel button to `cancel_export.set()` and use a queued Qt signal
to report the worker's result or exception to the GUI.

The worker keeps an existing destination intact when a write fails or is
cancelled before replacement. Use `snapshot.write_excel` with the optional
Excel dependency. Cancellation is checked between rows and before replacement.

## Manual GUI checks

1. Run the job register example. Sort the value column both ways, narrow the
   window, scroll horizontally, and check truncated cells show their full text
   on hover.
2. Tab and Shift+Tab through the view and controls. Navigate with arrow keys,
   test range selection and open table actions with Alt+Down. Check that
   Ctrl+C copies the current cell and Ctrl+Shift+C copies selected rows.
3. In the search and filter example, combine search with two column filters.
   Apply a blank filter value to reset the chosen column and use **Reset** to
   clear all column filters. The number on **Reset** shows how many are active.
4. In the editable example, press F2, commit a valid price, then try invalid
   text. Check for a rejection message and the retained editor input. Correct
   the entry, then try Escape to cancel a separate edit.
5. In the theme showcase, switch themes and try compact density.
   In auto mode, change the operating system colour scheme on a platform that
   reports scheme changes to Qt.
6. Check the named view, headings, badge text and editing feedback with NVDA
   or Narrator. Test the system palette with Windows contrast themes, and check
   font and layout at 125%, 150%, and 200% scaling, mixed DPI and RTL.

[Examples](../examples/) · [API reference](api-reference.md)
