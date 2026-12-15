# Data sources and workers

Choose where filtering happens before you design the controls.

| Data source | Start with | Scope of local search and sort |
| --- | --- | --- |
| Small collection or dataframe | `DataTable(data=...)` | All loaded rows |
| JSON GET endpoint | [`load_api()`](http-apis.md) | All rows in the selected response array |
| Numbered or offset JSON API | [`load_paged_api()`](http-apis.md#browse-a-paginated-endpoint) | One page. Map global requests through `ApiPagination` |
| Slow file, service or query with a manageable result | `load_async()` or `load_sql()` | All rows delivered so far |
| Existing SQLite query, unknown columns | `DataTable.from_query()` | The materialised result |
| Dataset too large to keep in memory | `PageController` and `DataSource` | One page. Use `PageRequest` for global operations |

## Load without freezing the window

Configure the columns up front for non-blocking startup. A connection
factory must create a new connection on the worker. Bind parameters through
the driver. Use converters for database strings whose types are ambiguous.

```python
import sqlite3
from datetime import date
from decimal import Decimal

from qtdatatable import Column, DataTable


def connect():
    return sqlite3.connect("jobs.db")


table = DataTable(
    columns=[Column("customer").stretch(), Column("value").currency(), Column("due").date()],
    row_key="id",
    loading_overlay=True,
    show_row_count=True,
)
table.load_sql(
    connect,
    "SELECT id, customer, value, due FROM jobs WHERE office = ? ORDER BY id",
    ("Cardiff",),
    converters={
        "due": lambda v: date.fromisoformat(v) if v else None,
        "value": lambda v: Decimal(str(v)) if v is not None else None,
    },
    on_complete=lambda count: print(f"Loaded {count} jobs"),
    on_error=lambda error: print(str(error)),
)
```

This example expects a `jobs` table with the fields in the query. The
[worker demo](../examples/worker_fetch.py) runs without an existing
database. For a slow custom fetch, create and close resources within the
function or generator you pass to `load_async()`. Return ordinary Python
records. Use `on_complete` for counts and `on_success` only when you need a
full independent copy.

## Pick a refresh policy

- **Atomic load** keeps the current records through fetching, validation
  and cancellation. A successful load replaces all rows and the baseline.
- **Incremental load** replaces on the first validated batch and appends
  the rest. Set `incremental=True, batch_size=1000, buffer_size=2`.
  Cancelling retains delivered batches. Start a new request if you need a
  complete snapshot after an interruption.
- **Keyed sync** applies complete records on the GUI thread. Omitted IDs
  remain by default. Set `remove_missing=True` only when the input is a
  complete snapshot. Incoming IDs become accepted, even if they had local
  edits. Check for conflicts first.
- **Field patches** use `update_rows()`. They leave unspecified fields in
  place and count as pending edits.

`refresh()` repeats the last SQL or HTTP API request with its saved settings.
Managed loads reject pre-existing unsaved changes unless
you explicitly request replacement. Plain `load_async()` protects edits
made after launch. Check `has_changes()` before launching it when earlier
pending changes matter. The policy `"keep"` quietly discards conflicting
results, `"report"` also emits `load_conflict` and calls `on_error`, and
`"replace"` permits delivery.

## Page a large query

Run `python examples/pagination.py`. The example creates 243 temporary jobs.
Choose **Pending** to query the whole database, then move to the next page.
Changing page size starts again at the first page with the query intact.

![Job history with ten records, the total count and page controls](assets/pagination.png)

```python
from qtdatatable import DataTable, Filter, PageController, PageRequest, SQLiteSource

source = SQLiteSource(
    connect,
    "jobs",
    {"id": "id", "customer": "customer", "status": "status"},
    row_key="id",
    search_columns=["customer"],
)
jobs = DataTable(
    columns=["customer", "status"],
    row_key="id",
    ribbon=["columns"],
    sortable=False,
    column_menu=False,
)
pages = PageController(jobs, source, page_size=25, cache_pages=3)
pages.show_pagination([25, 50, 100])
pages.page_changed.connect(lambda page: print(page.count, page.totals))
pages.load(
    PageRequest(
        size=25,
        search="afon",
        filters=(Filter("status", "exact", "Pending"),),
        sort=(("customer", True),),
    )
)
```

`PageRequest.page` and `go_to()` use zero-based page numbers. The controls
show one-based page numbers. Showing controls does not start a request.
Call `go_to(0)` for an unfiltered first page or `load(request)` with
your own query. The request's size takes precedence over the controller's
initial size. Paging clears selection and pauses while edits are unsaved.

`pages.request` describes the last successfully displayed query, or the
initial request before any successful load. `pages.current` is the last
successful page or `None`. A failed or cancelled request leaves both
unchanged. `refresh()` bypasses cached pages. If you save changes to the
source, refresh before revisiting previously cached pages.

## Implement a provider

Implement `fetch_page(request, cancelled)` on an ordinary Python object.
It runs on a worker. The [provider examples](../examples/page_sources.py)
show a REST endpoint, a repository and a SQLAlchemy-backed SQLite source.

1. Apply global search and filters before counting. Include the totals for
   all matches in the same query snapshot.
2. Sort deterministically. Add a unique ID as the final tie-breaker.
3. Return `Page(rows, count, totals)`. A page must contain
   `min(size, max(0, count - page * size))` records. Return an empty page
   for an offset past the end. A backend with a smaller limit must collect
   enough results or reject the requested size.
4. Check the cancellation event between expensive operations. Set sensible
   network and query timeouts. Raise an exception to report failure.

A matching export checks page lengths and the reported count as it
streams. Concurrent updates can move rows across page boundaries without
changing the count. For a point-in-time report use a provider backed by a
consistent snapshot or export an immutable revision. The SQLite adapter
uses one read transaction **per page**.

## Search large tables

The ribbon waits 150 ms after typing and uses asynchronous search for
10,000 or more source rows. Calling `search()` explicitly always completes
synchronously. For a custom search bar, connect the result before starting.

```python
table.search_finished.connect(lambda text, count: print(text, count))
table.search_async("afon")
```

The GUI prepares batches of at most 256 rows and keeps at most two waiting
for the worker. This keeps application formatters on the GUI thread.
The result replaces the applied search once. New queries, cancellation or
a data revision discard pending results without a completion signal. Keep
the event loop running. Waiting for the worker with `join()` on the GUI
thread can block further preparation.

Narrow `search_columns` to the fields people use and leave expensive work
out of formatters. The final Qt filter pass still runs on the GUI thread.
For very large datasets, send the query to the provider. See the
[measurements and CI budgets](benchmarks.md).
