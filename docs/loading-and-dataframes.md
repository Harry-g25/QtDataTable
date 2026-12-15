# Loading and dataframes

For a slow feed, the important decisions are when the first records
should become visible and what the user should see if the feed stops.
Use a running Qt application for these examples. Each section stands alone.

## Deliver a stream in batches

```python
from qtdatatable import Column, DataTable

jobs = DataTable(
    columns=[Column("name").stretch(), Column("units").integer()],
    row_key="id",
    show_row_count=True,
    loading_overlay=True,
)


def fetch_jobs():
    for number in range(1, 2501):
        yield {"id": number, "name": f"Job {number}", "units": number % 20}


received = []
jobs.load_async(
    fetch_jobs,
    incremental=True,
    batch_size=1000,
    buffer_size=2,
    on_progress=received.append,
    on_complete=lambda count: print("Completed", count, received),
    on_error=lambda error: print("Stopped", error),
)
```

After the event loop delivers all three batches the output is
`Completed 2500 [1000, 2000, 2500]`. Progress is cumulative. The worker
prepares ordinary records while Qt applies each batch on the GUI thread.
`buffer_size` bounds queued batches. Every delivered record stays in the
table. Use [pagination](data-sources-and-workers.md#page-a-large-query)
when the complete result would exceed your memory budget.

| Event | Default atomic mode | Incremental mode |
| --- | --- | --- |
| Worker starts | Previous rows stay available | Previous rows stay until the first accepted batch |
| First valid batch | Delivered only once the result is complete | Replaces previous records and establishes the new baseline |
| Later batch | Part of the same replacement | Appends accepted records and reports the cumulative count |
| Empty successful result | Clears the table | Clears the table |
| Cancellation | Keeps the existing rows | Keeps already delivered rows |
| Failure with default options | Keeps the existing rows | Keeps delivered batches and displays an error |

Use `clear_on_error=True` only when the app should discard the displayed
data on a load error. Do not assume that a partial result is complete.
Disable actions that require all rows until the completion callback fires.

## Choose a completion hook

- `on_progress(count)` and `load_progress` report incremental delivery.
- `on_complete(count)` and `load_completed` are suitable for enabling controls
  and showing a completion count. The callback runs before the signal.
- `on_success(rows)` receives an independent copy after successful delivery.
  For large tables prefer the count-only hook to avoid a full data copy.
- `on_error(error)` receives a fetch or validation exception. A conflicting
  edit also reaches this callback with `conflict_policy="report"`.
- `cancel_load()` discards the active request. Cancelled and superseded
  requests suppress completion callbacks. Update any host controls when
  you cancel and set driver timeouts for potentially blocked I/O.

Never wait on `thread.join()` from a GUI handler. Queued deliveries require
the event loop and the worker can wait for free buffer space. Keep widget
references out of the fetch function and do not reuse a GUI-thread cursor.

## Convert a DB-API cursor

```python
import sqlite3
from contextlib import closing

from qtdatatable import iter_rows_from_cursor, rows_from_cursor

with closing(sqlite3.connect(":memory:")) as db, closing(db.cursor()) as cursor:
    sql = "SELECT 7 AS id, 'Dock' AS site UNION ALL SELECT 9, 'Yard'"
    cursor.execute(sql)
    records = list(iter_rows_from_cursor(cursor, batch_size=1))
    assert records == [{"id": 7, "site": "Dock"}, {"id": 9, "site": "Yard"}]
    cursor.execute(sql)
    assert rows_from_cursor(cursor) == records
```

`rows_from_cursor` reads the remaining rows at once. The iterator uses
`fetchmany` and must finish while the cursor is open. For a generator-based
loader put `yield from iter_rows_from_cursor(cursor)` inside the connection
context. Both helpers preserve the driver's native values. Use unique
aliases for repeated names in joins. The driver fetch size and the Qt
delivery batch size are independent.

## Use pandas

Install the `frames` extra to run both dataframe examples. When using a
checkout run `python -m pip install -e ".[frames]"`.

```python
import pandas as pd

from qtdatatable import Column, DataTable, rows_from_pandas

frame = pd.DataFrame(
    {"units": pd.array([5, None], dtype="Int64")},
    index=pd.Index(["A", "B"], name="sku"),
)
stock = DataTable(
    columns=[Column("sku"), Column("units").integer()],
    row_key="sku",
    data=rows_from_pandas(frame.reset_index()),
)
assert stock.get_row_ids() == ["A", "B"]
assert stock.get_cell("B", "units") is None
stock.set_cell("B", "units", 9)
reviewed = pd.DataFrame.from_records(stock.get_data()).set_index("sku")
assert reviewed.loc["B", "units"] == 9
assert pd.isna(frame.loc["B", "units"])
```

The adapter skips the index. `reset_index()` makes it a field. Duplicate
headings raise an error. Convert non-string headings and choose how to
flatten nested cells before loading. Missing scalar values become `None`.
Dataframe edits and table edits are independent. Reapply the desired
dtypes when converting back.

## Use Polars

```python
from math import isnan

import polars as pl

from qtdatatable import Column, DataTable, rows_from_polars

measurements = pl.DataFrame({"id": [1, 2, 3], "value": [2.5, None, float("nan")]})
readings = DataTable(
    columns=[Column("value").number()],
    row_key="id",
    data=rows_from_polars(measurements),
)
assert readings.get_cell(2, "value") is None
assert isnan(readings.get_cell(3, "value"))
readings.set_null_filter("value")
assert readings.get_row_ids("visible") == [2]
```

Polars nulls become `None`. A floating-point NaN remains NaN. If both
should count as missing, normalise the frame before conversion. For either
adapter, Python datetime conversion has microsecond precision. Keep a
separate integer timestamp if the original precision matters.
