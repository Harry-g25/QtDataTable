# Load records from HTTP APIs

Use `DataTable.load_api()` when a JSON GET endpoint supplies the rows.
The request, JSON decoding and row conversion happen on a worker. The
widget updates on the Qt thread once the records pass validation. The
standard library handles HTTP, so no additional package is required.
Try [the local API demo](../examples/api_table.py) to see it running
without credentials or an external service.

## Connect a JSON endpoint

If the response is a top-level array of dictionaries with fields that
match your columns, supply the URL alone. For a response such as
`{"data": {"items": [{"id": 42, "customer": "Afon", "units": 6}]}}`,
specify the path to the array.

```python
from qtdatatable import Column, DataTable

jobs = DataTable(
    columns=[Column("customer").stretch(), Column("units").integer()],
    row_key="id",
    loading_overlay=True,
    show_row_count=True,
)
jobs.load_api("https://api.example.com/jobs", rows_path="data.items")
```

Run the snippet with a `QApplication` and replace the example URL with
your endpoint. Fields match column keys. A configured `row_key` must
exist on every record and be unique. The ID can remain undisplayed.
Use a sequence such as `rows_path=["data.items"]` if the response has a
literal key containing a dot. An empty array is a successful empty result.
A missing key, a null array or a non-object item is reported as an error.

## Pass parameters and convert fields

Use `params` for additional query parameters and `headers` for
authentication or content negotiation. Values are URL-encoded. A sequence
becomes repeated parameters, such as `status=open&status=pending`.
Use string values for an API that expects specific boolean spellings.

```python
def to_record(item):
    return {
        "id": item["job_id"],
        "customer": item["account"]["display_name"],
        "units": int(item["quantity"]),
    }


def report_error(error):
    print(str(error))


jobs.load_api(
    "https://api.example.com/jobs",
    rows_path="data.items",
    params={"status": ["open", "pending"], "limit": 100},
    headers={"Authorization": f"Bearer {token}"},
    map_row=to_record,
    timeout=8,
    on_complete=lambda count: print(f"Loaded {count} jobs"),
    on_error=report_error,
)
```

Here `token` comes from your application's credentials. Pass credentials
in headers and use HTTPS for a remote service. Redirects may follow the
same scheme, host and port. Cross-origin redirects fail. The timeout is
in seconds and applies to blocking socket operations. It is not an overall
request deadline. There are no automatic retries.

The mapper receives one decoded JSON object at a time and returns a
record. Use it to flatten nested fields, rename keys, and convert date
or numeric strings to native values. Mapping runs on the worker, so keep
widget access in the completion callbacks. A failed conversion reports
the item number. Use the exception's cause to investigate its details.
HTTP, connection, decoding and response-shape errors arrive as
`ApiLoadError`. Its `status` holds the HTTP code if available.
Normal table validation errors, such as duplicate IDs, keep their types.

## Refresh without losing edits

```python
jobs.refresh(on_complete=lambda count: print(f"Refreshed {count} jobs"), on_error=report_error)
```

`refresh()` repeats the most recent `load_api()` or SQL request, including
the URL, parameters, headers and mapper for an API. Supply callbacks again
when refreshing. If credentials have rotated or parameters have changed,
call `load_api()` with the new values.

A successful normal load replaces the rows and establishes a fresh
baseline. The default reports a conflict if someone edits during the
request. If there are already pending edits, the call raises
`LoadConflictError` before starting a worker. Resolve those edits first,
or pass `conflict_policy="replace"` if your application allows discarding
them. A failed normal load keeps the previous rows. Call `cancel_load()`
to discard a pending result. An in-flight socket operation can continue
until it returns or times out. Use completion signals or callbacks to
update the GUI.

## Reuse the adapter or use an existing client

```python
from qtdatatable import JsonApiSource

source = JsonApiSource("https://api.example.com/jobs", rows_path="data.items")
jobs.load_async(source.fetch_rows, conflict_policy="report", on_error=report_error)
```

Use `JsonApiSource` to keep an endpoint configuration separate from
a widget or to fetch its rows from your own worker. `fetch_rows()` is
a blocking iterator. The example hands it to the existing worker loader.
When you call `load_async()` directly, reload by calling it again with
the same fetcher.

If your application already has an HTTP client, give `load_async()` a
function that fetches through that client and returns the records. This
works for POST endpoints and custom authentication, retries, or pagination.
For an append or merge, fetch in your application worker and deliver the
completed rows through a queued Qt signal. On the GUI thread call
`add_rows()` for new IDs, or `sync_rows()` to reconcile complete records
by ID. Appended rows count as pending insertions. Synced records become
accepted, so resolve local edits on the affected IDs before syncing.

`load_api()` loads one response. For endpoints with numbered or offset
pages, use `load_paged_api()` to connect navigation to the server.

## Browse a paginated endpoint

```python
from qtdatatable import Column, DataTable

jobs = DataTable(columns=[Column("customer"), Column("units").integer()], row_key="id")
pages = jobs.load_paged_api("https://api.example.com/jobs")
```

This fetches page 1 with `page_size=25`. For example, a response
`{"results": [...], "count": 81}` creates four pages. The pager shows
the current page and total, and clicking **Next** requests the next page.
Rows on a new page replace the old rows. The controller caches up to
three pages by default. Refresh bypasses the cache.

Configure the stable row ID when constructing the widget. Use
`rows_path`, `params`, `headers`, `map_row` and `timeout` as with
`load_api()`. A paged mapper must return a dictionary with the ID.
The `on_error` callback handles errors from the first request and
later navigation. Errors show in the footer and leave the loaded page
in place. Use `pages.page_changed` to observe successfully loaded
pages, and `pages.go_to(0)` to navigate to the first page from code.
Page indices in the controller start at zero.

With no explicit path, the adapter checks for an array at the root or
under `results`, `items`, `rows`, `records` or `data`. It also looks
under the `data` object. It looks for a total in the `X-Total-Count` header
or for fields like `total`, `total_count`, `totalCount` or `count` in
the root or common `pagination`, `meta` and `data` objects. If the API
reports only a total number of pages, the adapter fetches the last page
as well to calculate an exact row count. An explicit count or page path
overrides discovery.

## Configure API pagination

For an endpoint that takes `skip` and `limit` and reports the total at
`meta.matching`, configure it when loading the endpoint.

```python
from qtdatatable import ApiPagination

pages = jobs.load_paged_api(
    "https://api.example.com/jobs",
    rows_path="payload.jobs",
    pagination=ApiPagination(
        mode="offset",
        page_param="skip",
        size_param="limit",
        count_path="meta.matching",
    ),
    page_size=50,
    page_sizes=(25, 50, 100),
    cache_pages=0,
)
```

| Option | Behaviour |
| --- | --- |
| `mode` | `"page"` sends a page number. `"offset"` sends the zero-based row offset. |
| `page_param` and `size_param` | Query parameter names. They override any values already in the URL or `params`. |
| `first_page` | The API's first page number, typically 1 or 0. Offset mode always starts at zero. |
| `count_path` | The JSON field containing the total matching row count. Use a sequence of keys for literal dots. |
| `pages_path` | The JSON field containing the total number of pages when a row count is unavailable. |
| `count_header` | The header containing an integer total. Set to `None` to skip the header. |
| `page_size` | The initial number of rows requested per page. For a fixed-size endpoint, set the exact size and use `size_param=None`. |
| `cache_pages` | The maximum number of pages cached per query. Zero disables the cache. |
| `query_params` | A function that maps a `PageRequest` to query parameters for global search, sort or filters. Runs on the worker. |

The API must honour page geometry and provide a total row or page count.
For fixed page sizes, the size picker is hidden on startup. Use
`page_sizes=None` when showing the controls again. APIs that expose only
opaque cursors or `next` links need a backend-specific navigation adapter.
The library cannot derive an exact page count from a single cursor response.

## Choose the page controls

Set `show_pagination=False` to use your own navigation. Pages still load
on demand. Use `page_sizes=None` to hide just the size picker, and set
`show_navigation`, `show_count` or `show_refresh` to `False` to hide
the Previous and Next buttons, the page summary or the Refresh button.
An empty set of controls takes no space. At runtime use
`pages.hide_pagination()` or `pages.show_pagination()` with your options.
Use `table.load_api()` when the widget should have no paging behaviour.

Local search, sorting, filters, selection and totals operate on the
currently loaded page. Use regular widget settings such as
`ribbon=[]`, `sortable=False` and `column_menu=False` to hide local query
controls. To search the entire API, map the global request explicitly.

```python
from qtdatatable import ApiPagination, PageRequest

pages = jobs.load_paged_api(
    "https://api.example.com/jobs",
    pagination=ApiPagination(query_params=lambda request: {"q": request.search}),
)
pages.load(PageRequest(size=pages.request.size, search="afon"))
```

For a global sort or filter, map the corresponding fields from
`PageRequest` to the request over HTTP. Use `JsonApiPageSource` with your
own `PageController` to reuse the adapter across widgets. For APIs with
different request or response contracts, implement a
[custom page provider](data-sources-and-workers.md#implement-a-provider).
