# API reference

Use this guide for behaviour, defaults, return values and errors. The
[API index](index.html#api-index) lists the full signatures and public
fields. Search by method name with **/** on the website.

```python
from qtdatatable import (
    BadgeStyle,
    Column,
    ColumnConfig,
    Filter,
    FilterGroup,
    PageRequest,
    PageController,
    SQLiteSource,
    DataTable,
    TableColumn,
    ThemeConfig,
    rows_from_cursor,
)
```

## DataTable

`DataTable(parent=None, *, columns, data=(), row_key=None, searchable=True,
search_columns=None, search_cache_bytes=33554432, sortable=True, filterable=True, ribbon=None, selectable=True, selection_mode="single",
editable=False, row_style=None, theme="auto", locale_name=None, show_row_numbers=False, alternating_rows=False,
row_height=None, accessible_name="Data table", show_row_count=False, show_changes=False,
loading_overlay=False, column_menu=True, movable_columns=False, stretch_columns=False, collapse_filters_at=None)` constructs a QWidget.

| Argument | Behaviour |
| --- | --- |
| `parent` | Optional parent widget. Add the result to a layout or call `show()`. |
| `columns` | Non-empty sequence of distinct names, `ColumnConfig` objects, configuration mappings or `Column` builders. A name serves as both key and title. |
| `data` | Iterable of position-based sequences or field mappings. Positional rows must match the column count. Mapping rows may omit fields, which display as blanks, and carry extra metadata. |
| `row_key` | Optional mapping field for a non-blank, hashable ID with stable value equality. Each ID must be present and unique. Updates preserve the ID. |
| `ribbon` | Ordered sequence of `"search"`, `"filters"` and `"columns"`. An explicit sequence overrides the control defaults. An empty sequence takes no space. |
| `search_columns` | Optional allowlist of configured keys. A column with `.no_search()` is always excluded. |
| `search_cache_bytes` | Estimated budget shared by row search text and repeated formatted dates and badges. Defaults to 32 MiB. Zero disables both. |
| `row_style` | A callable receiving a row snapshot and returning a `CellStyle` or `None`. |
| `locale_name` | Optional Qt locale such as `"de_DE"` for default date formats, numeric separators and currency placement. Explicit formats take precedence. Input remains ISO and decimal-point based. Install Qt translations before construction to translate interface strings. |
| `loading_overlay` | Show loading feedback over existing rows with a Cancel button for worker loads. |
| `searchable` | Shows the search input. The Python method is available even when the input is hidden. |
| `sortable` | Enables sorting by header click and the table menu. The Python method remains available for sortable columns. |
| `filterable` | Shows column-filter controls if any column allows filtering. Python filters remain available. |
| `selectable` | Enables row selection. Click signals work independently. |
| `selection_mode` | `"single"` replaces the selection. `"multiple"` supports Ctrl and Shift selection and adds rows on successive `select_row()` calls. `"cells"` enables rectangular cell selection. |
| `editable` | Default editing policy for columns. Individual columns may override it. |
| `theme` | `"auto"`, `"light"`, `"dark"`, `"system"`, or a `ThemeConfig`. |
| `show_row_numbers` | Shows one-based display positions. |
| `alternating_rows` | Uses alternating row backgrounds. |
| `row_height` | Explicit row height in Qt logical pixels. With `None`, normal density starts at 36 pixels and grows for larger fonts. |
| `accessible_name` | Name announced for the table view. Use a name specific to the records it displays. |
| `show_row_count` | Shows the matching and total row counts in the footer when rows are visible. |
| `show_changes` | Shows the number of distinct pending rows in the footer when positive. |
| `column_menu` | Enables the header context menu, Alt+Down table actions and Ctrl+Shift+C row copy. |
| `movable_columns` | Allows users to drag headers to change visual column order. |
| `stretch_columns` | When enabled, all columns without a fixed width share the spare viewport width after minimums. The default keeps per-column sizing. |
| `collapse_filters_at` | Optional logical-pixel width below which the filter controls open vertically from a Filters button. |

Column cell values accept strings, integers, floats, `Decimal`, `date`,
`datetime`, booleans and `None`. Use native numbers and dates for typed
formatting and sorting. Mixed scalar types remain valid. Metadata outside the
configured columns can contain values that support `copy.deepcopy()`.
Dictionary outputs always include stored metadata, regardless of column
visibility. Without `row_key`, generated IDs are increasing integers scoped to
one widget and remain unique across replacements and clears.

### Data

| Method | Arguments, return and example |
| --- | --- |
| `set_data(data)` | Supersedes a pending load and validates an iterable of rows before replacing the dataset. Resets selection and reapplies current search, filters and sorting. Returns `None`. Example `table.set_data(new_jobs)`. |
| `get_data(scope="all")` | Returns deep-copied dictionaries in insertion order for `"all"`, or filtered and sorted order for `"visible"`. Example `matching = table.get_data("visible")`. |
| `get_row(row_id)` | Returns an independent record including metadata. Looks up the ID directly and raises `KeyError` if it is unknown. |
| `get_row_ids(scope="all")` | Returns stable IDs in insertion order or filtered display order. This also exposes IDs generated by the constructor and `set_data()`. |
| `has_row(row_id)` | Returns whether the ID exists, including filtered-out rows. |
| `get_cell(row_id, column_key, *, formatted=False)` | Returns a copy of one raw cell, or its display text. An absent field returns `None` or formatted `""`. |
| `set_cell(row_id, column_key, value)` | Updates one configured column using the rules of `update_row()`. Accepts raw values independently of UI editing permissions and editor validators. The row key stays immutable. |
| `get_column_values(column_key, scope="all", *, formatted=False)` | Returns a list of raw copies or display strings, including for hidden columns. Use `"visible"` for filtered display order. |
| `find_row_ids(column_key, value, *, mode="exact", scope="all")` | Returns matching IDs without changing filters or selection. Uses raw equality or `"contains"` as in `set_filter()`. Exact `None` finds absent and null values. Use `scope="visible"` to search current results in display order. |
| `add_row(row)` | Appends a sequence or mapping, returning its stable ID. Example `ident = table.add_row({"id": "J-42"})`. |
| `add_rows(rows)` | Validates and inserts an iterable in one batch, returning IDs in input order. Example `ids = table.add_rows(new_jobs)`. |
| `update_row(row_id, changes)` | Applies a field mapping by ID. The row-key field is immutable. Returns `None` and emits `data_changed` for changed fields. Example `table.update_row("J-42", {"status": "Completed"})`. |
| `update_rows(changes)` | Takes a mapping from IDs to field mappings. Validates all rows before updating. Field events follow the input mapping order. |
| `delete_row(row_id)` | Removes a record by ID and returns `None`. Example `table.delete_row("J-42")`. |
| `delete_rows(row_ids)` | Validates all IDs before removing them. Repeated IDs count once. Contiguous source ranges are removed from last to first. |
| `clear()` | Supersedes a pending load, removes all rows and returns `None`. Column definitions, sort, search and filters remain configured. Example `table.clear()`. |
| `row_count(visible=False)` | Returns the source count or the number of matching rows. Example `count = table.row_count(visible=True)`. |
| `set_status(state="ready", *, message=None)` | Shows `"loading"` or `"error"` feedback while retaining displayed rows. `"ready"` derives the footer from the current records and filters. All changes run on the GUI thread. |

### Synchronisation and change tracking

`sync_rows(rows, remove_missing=False)` needs a configured `row_key`. Each
incoming row is a **complete record**. Updates keep their position, new IDs
append in input order and omitted IDs remain unless `remove_missing=True`.
All rows are validated first. Surviving visible selections and scroll offsets
are retained within the new bounds. Incoming records become accepted data.
Use `update_rows()` for partial field patches. A complete sync replaces the
baseline, so save unsaved edits first.

`has_changes()` reports whether the source differs from its accepted baseline.
`pending_count()` counts distinct inserted, changed and deleted IDs. Both
use an incrementally maintained set. `changes_changed(count)` fires only
when that count changes. Set `show_changes=True` for a footer indicator.
`get_changes()` returns independent dictionaries indexed by stable ID.
`inserted` and `updated` contain current records, `deleted` and `original`
contain accepted records for deletions and edits, and `fields` contains tuples
of changed keys for edits. The convenience methods `get_inserted_rows()`,
`get_updated_rows()` and `get_deleted_rows()` return lists of records.
`accept_changes()` establishes a new baseline. `revert_changes()` resets
the model to accepted records in original order, restoring deleted IDs and
discarding additions. Both clear edit history and error markers.
`set_row_error(id, message)` leaves edits available for retry and displays
the message in feedback and the row tooltip. Pass `None` to remove it.

### Background loading

`load_async(fetch_rows, *, on_success=None, on_error=None, clear_on_error=False, conflict_policy="keep", on_complete=None, on_progress=None, incremental=False, batch_size=1000, buffer_size=2)`
calls `fetch_rows()` and consumes its iterable on a daemon worker thread. It
returns the `threading.Thread` for observing the worker. The worker can finish
before the Qt event loop delivers the result. Use the callbacks to observe GUI
completion.

- Call `load_async()` and `cancel_load()` on the GUI thread. Create, use and
  close database connections and cursors inside `fetch_rows()` or its
  generator. Return the same row shapes accepted by `set_data()`.
- While loading, the footer shows loading status and existing rows stay visible.
  After the GUI applies a result through `set_data()`, the footer returns to
  ready and `on_success(rows)` receives independent row dictionaries in source
  order.
- If fetching, iteration or row validation raises an exception, the footer
  shows an error and `on_error(error)` receives the exception on the GUI thread.
  `clear_on_error=True` clears the rows before reporting the error. By default
  the previous rows stay visible.
- `cancel_load()` returns `None`, discards a pending result and restores ready
  status with the current rows. A newer load, `set_data()`, `clear()` or widget
  destruction also invalidates a pending result and suppresses its callbacks.
  Cancellation and destruction return immediately. A blocking database call
  may continue until its driver returns.

The worker prepares independent records and validates each batch before
delivery. The default applies the entire result atomically. Incremental mode
replaces the old rows with the first batch and appends subsequent batches.
`buffer_size` limits outstanding batches. Cancellation keeps applied batches.
A later error keeps them unless clearing was requested. `on_progress(count)`
and `load_progress` report cumulative incremental counts. `on_complete(count)`
and `load_completed` avoid a snapshot unless `on_success` is also registered.
Process Qt events while loading so the worker can obtain buffer space.

The policy applies when a local insert, deletion or edit occurs **after**
launch. `"keep"` discards the result silently, including failed loads with
`clear_on_error=True`. `"report"` preserves edits and sends a `LoadConflictError`
through `load_conflict` and `on_error`. `"replace"` explicitly allows the
normal delivery or error policy to proceed. With incremental loading, this
continues the remaining batches. Already displayed batches stay in place.

### Cursor conversion

`rows_from_cursor(cursor)` fetches the remaining results into a list of plain
dictionaries. It uses `cursor.description` to name positional and `sqlite3.Row`
values. Mapping results keep their keys. All raw values are preserved, including
fields used as `row_key`. An empty result set returns `[]`. Missing result
metadata, duplicate result names and positional rows of the wrong width raise
`ValueError`. The caller owns and closes the cursor.

`iter_rows_from_cursor(cursor, batch_size=1000)` performs the same conversion
using `fetchmany()`. Neither helper closes a caller-owned cursor.

### HTTP JSON

`load_api(url, *, rows_path=None, params=None, headers=None, map_row=None,
timeout=10.0, conflict_policy="report", **options)` runs an HTTP GET and
feeds JSON records into `load_async` on a worker. The default response is
an array of objects. Supply a dotted path or a sequence of object keys to
extract a nested array. Pass query parameters, request headers and an
optional per-object mapper. Timeout is in seconds per blocking socket
operation. Extra options such as `on_complete` and `on_error` go to the
worker loader. A failed load preserves the current records by default.

`JsonApiSource(url, *, rows_path=None, params=None, headers=None, map_row=None,
timeout=10.0)` configures a reusable endpoint. Its `fetch_rows()` method
returns a blocking iterator of records to consume on a worker.
`ApiLoadError.status` reports the HTTP status when known.
See [the API walkthrough](http-apis.md) for authentication headers, row
conversion, cancellation and refresh.

`load_paged_api(url, **options)` starts an on-demand page load and returns a
`PageController`. It uses `page=1&page_size=25` by default, looks for a
common array and total field, and shows page controls. It requires a stable
`row_key` on the table. Call `refresh()` on the table or controller to bypass
the cache and reload the current page. Pending edits must be resolved first.

`ApiPagination` maps request parameters, numbering and count metadata.
`JsonApiPageSource` implements `DataSource` for apps that construct their
own controller. See [API pagination options](http-apis.md#configure-api-pagination)
and [page controls](http-apis.md#choose-the-page-controls).

### SQL and dataframes

`load_sql(connection_factory, sql, params=(), converters=None, **options)`
opens and closes a DB-API connection and cursor on a worker. Supply driver
placeholders in SQL and pass sequences or mappings as bound parameters.
Converters map keys to functions, including for nulls. For example, use
`{"due": lambda v: date.fromisoformat(v) if v is not None else None}`.
`refresh(**options)` repeats the last SQL or HTTP API request. These methods use `load_async` options
and default to reporting conflicts. If there are already unsaved changes,
they raise `LoadConflictError` before launch unless replacement is explicit.

`DataTable.from_query(factory, sql, params=(), exclude=(), overrides=None,
converters=None, **widget_options)` waits for a dedicated worker to discover
result names and read data. For non-blocking startup use `load_sql` with
known columns. Homogeneous native booleans, integers, floats, decimals, dates
and datetimes receive typed columns. Mixed and empty fields default to text.
Pass a mapping of query keys to definitions in `overrides`. Excluded fields
remain metadata and can serve as `row_key`. See the
[transactional example](../examples/sqlite_invoices.py).

The optional `frames` extra installs pandas and Polars. `rows_from_pandas(df)`
yields dictionaries without the index, maps missing scalar values to `None`
and converts NumPy scalars and timestamps to Python values.
`rows_from_polars(df)` uses named Python rows, preserving NaN and converting
null to `None`. Python datetimes have microsecond precision. Convert nested
values before displaying them or retain them as metadata.

### Column helpers

`TableColumn(key, title=None, width=None, align=None, **options)` returns a
validated `ColumnConfig`. It accepts the canonical options in the
[customisation guide](customisation.md). It also accepts the following aliases,
which are available in column mappings as well.

| Alias | QtDataTable option |
| --- | --- |
| `align` | `alignment` with `"left"`, `"center"` or `"right"`. |
| `date_format`, `datetime_format` | `format` for the corresponding column type, using `strftime` patterns with native Python dates or datetimes. |
| `badge_colors` | `badges` for `type="badge"`. Each value is a single colour or a `(light, dark)` pair. |

`Column(key)` builds a column definition by chaining methods. Pass the builder
directly in `columns`. A table reads and validates the definition when it is constructed.

- `.title(text)`, `.width(pixels)`, `.align(alignment)`, `.hide()` and `.no_sort()`
  configure the heading and presentation.
- `.min_width(pixels)` sets a lower bound. `.stretch()` shares spare space and cannot be combined with `.width()`.
- `.no_search()` excludes the column from global search. `.no_filter()` disables column filters.
- `.editable(enabled=True)` overrides the editing policy. `.validate(func)` checks parsed editor values and returns an error message or `None` to accept.
- `.text()`, `.integer(format=None)`, `.number(format=None)`,
  `.currency(symbol="£", format=None)`, `.percentage(format=None, percentage_input="fraction")`,
  `.date(fmt=None)`, `.datetime(fmt=None)`, `.boolean()` and `.badge(colors=None)`
  choose a type. Numeric types use Python format specifiers such as `",.2f"`
  or `".1%"`. Set `percentage_input="points"` for values such as `25` representing 25%.
- `.fmt(func)` sets a formatter callable that receives the raw cell value and
  returns a string. Update legacy formatters to take one argument.

### Editing and presentation

```python
columns = [
    Column("customer_id").lookup({1: "Afon", 2: "Meridian"}).editable().required(),
    Column("units").integer().editable().minimum(1).maximum(100),
    Column("price").currency(),
    Column("total")
    .currency()
    .computed(lambda row: row["units"] * row["price"], dependencies=["units", "price"]),
]
```

- `.choices(strings_or_mapping)` and `.lookup(id_to_label)` restrict non-null
  values to listed keys. Editors display unique labels. Sorting and formatted
  copy use labels. Search matches both representations. Exact filters, raw
  copy, CSV and Excel use stored values. Blank editor input means null.
- `.computed(func, dependencies=[...])` evaluates a snapshot on input and
  after dependency updates, including chains. Callbacks must be pure and
  worker-safe when using background loading. Cycles are rejected. Computed
  values are read-only and participate in search, sorting and exports.
- Chain `.required()`, `.minimum(bound)`, `.maximum(bound)`, `.max_length(n)`
  and `.validate_row(lambda value, candidate: ...)`. Return an error message
  or `None` from validators. These checks apply to user edits, paste, clear, replace and file imports.
- `.primary()` emphasises a column. `.style(rule)` resolves a `CellStyle`
  with optional `background`, `foreground` and `bold`. Selection overrides
  hover, then cell rules override row rules. Focus draws inside the cell,
  pending edits have a corner marker and errors have a separate underline.
- `.progress(percentage_input="fraction")` pairs a bar with accessible
  percentage text. `.checkbox().editable()` toggles on click or Space.
  `.action(label)`, `.icon(glyph)` and `.link()` emit `action_triggered(id, key)`
  by click, Space or Return. The application decides what to open.
- `.multiline()` uses a temporary text editor with Return for new lines.
  Increase row height for more lines. `.duration()` formats integer seconds,
  `.tags()` displays comma-separated text, and `.thumbnail()` accepts local
  image file paths. Use only trusted image paths.
- `paste(text=None)` reads tab-separated data from a string or the clipboard
  at the current cell, following visible column order. Invalid rectangles,
  read-only cells and validation failures abort the batch. `undo()` and
  `redo()` return whether one edit or grouped update was applied. Standard
  platform shortcuts are enabled. History holds up to 100 update batches
  and clears on structural changes, sync, replacement, accept or revert.

### Selection

| Method | Arguments, return and example |
| --- | --- |
| `get_selected_rows()` | Returns deep copies of selected records in display order. Example `rows = table.get_selected_rows()`. |
| `get_selected_ids()` | Returns selected stable IDs in display order. Example `ids = table.get_selected_ids()`. |
| `clear_selection()` | Deselects all rows and returns `None`. Example `table.clear_selection()`. |
| `select_row(row_id)` | Selects and scrolls to the row. Returns `True` on success or `False` when selection is disabled or a filter hides the record. Example `found = table.select_row("J-42")`. |
| `select_rows(row_ids, *, replace=True)` | Replaces selection with the matching IDs in one operation. Skips filtered rows and duplicates. Unknown IDs raise before selection changes. Use `replace=False` to add in multiple mode. Single mode accepts at most one distinct visible ID. |
| `select_all()` | Selects all matching rows in multiple mode. Does nothing in single or disabled mode. |
| `scroll_to_row(row_id)` | Scrolls without selecting, even when selection is disabled. Returns `False` for filtered rows and `True` otherwise. |
| `update_selected_rows(changes)` | Applies one field mapping to every selected ID through `update_rows()`. The batch uses the selection before any edits. |
| `delete_selected_rows()` | Removes all selected records through `delete_rows()`. An empty selection leaves the data unchanged. |
| `copy_selected_rows(*, include_hidden=False, formatted=True)` | Copies selected cells as tab-separated rows, quoting embedded tabs and line breaks. Uses displayed row and visual column order. The clipboard is left alone if there are no selected cells in scope. |

Sorting preserves selection by record. Filtering a record out removes it from
selection. Clearing the filter restores the row to view.
Ctrl+C copies the current cell in row mode or a rectangle in cell mode. Use Ctrl+Shift+C or the table menu
to copy selected rows. F2 or Return starts an edit and Escape cancels an edit.

### Cell selection and replacement

| Method | Behaviour |
| --- | --- |
| `select_cells(start_id, start_key, end_id, end_key)` | Selects a visible rectangle in `selection_mode="cells"`. Corners use stable IDs and field keys. Hidden or filtered endpoints raise `ValueError`. |
| `get_selected_cells()` | Returns a list of selected visible `(row_id, column_key)` pairs in display order. In row mode, includes every visible field in the selected rows. |
| `copy_selected_cells(formatted=True)` | Writes the selected cells as TSV. Set `formatted=False` for raw values. |
| `clear_selected_cells()` | Validates the entire selection and sets each visible selected cell to `None` in one edit. |
| `find_next(text, column_key=None, case_sensitive=False)` | Moves to the next visible, editable free-text or unrestricted badge match. Wraps once. Returns a boolean. |
| `replace_text(text, replacement, all_matches=False, column_key=None, case_sensitive=False)` | Replaces literal occurrences in the same scope. Returns the number of occurrences. The default includes the current cell and replaces one occurrence. |
| `show_find_replace()` | Opens or focuses the modeless Find and replace dialog. |
| `set_shortcut(action, key)` | Takes a Qt key string, `QKeySequence` or `None` to unbind. See [action names](editing-workflows.md#keyboard-shortcuts). |

Pass optional arguments to these methods by keyword. Both replace and
clear use the same validation rules as paste. Row actions continue to
operate on whole records even when only a single cell is selected.

### Search, filters and sorting

| Method | Arguments, return and example |
| --- | --- |
| `search(text)` | Immediately applies a case-insensitive substring query to columns with `searchable=True`, including hidden searchable columns. Matches raw or formatted text. Returns `None`. Example `table.search("afon")`. |
| `clear_search()` | Clears the query and returns `None`. Column filters continue to apply. Example `table.clear_search()`. |
| `set_filter(column_key, value, *, mode="exact")` | Matches a raw value by equality, including case for text, or matches a raw or formatted substring with `mode="contains"`. Booleans match only booleans. Pass `None` to clear that column. Returns `None`. Examples `table.set_filter("status", "Completed")` and `table.set_filter("status", None)`. |
| `set_null_filter(column_key, *, is_null=True)` | Matches absent or `None` cells. Use `is_null=False` for present values, including blank strings, zero and False. |
| `set_range_filter(column_key, *, minimum=None, maximum=None)` | Matches inclusive numeric or date/time bounds. Supply at least one bound and keep both in the same group. Dates and datetimes use the sort timeline. |
| `clear_filters()` | Clears all column filters and returns `None`. The global query continues to apply. Example `table.clear_filters()`. |
| `clear_search_and_filters()` | Clears search, pending input and all column filters in one pass. Keeps sorting. |
| `sort_by(column_key, ascending=True)` | Sorts by raw values in the requested direction and returns `None`. Example `table.sort_by("value", ascending=False)`. |
| `clear_sort()` | Restores insertion order and returns `None`. Example `table.clear_sort()`. |

Single-column setters replace that field’s top-level predicates. Top-level filters combine with AND, including the global query. Pass `None` to `set_filter` to clear any predicate on that column. The filter bar parses
numeric, boolean, and date values for **Equals**. **Contains** accepts text.
Apply a blank value to remove the current column's filter.

Mixed columns group values in ascending order as numbers, dates and times,
booleans, and case-folded text. Descending reverses these groups.
Missing values, empty strings and NaNs appear at the end in either direction.
Ties preserve insertion order. Aware datetimes sort by UTC time. Naive
datetimes sort by wall-clock time on the same timeline and dates represent
midnight. Use consistent timezone conventions in one column.

### Columns, themes and export

| Method | Arguments, return and example |
| --- | --- |
| `hide_column(column_key)` | Hides a column and returns `None`. Example `table.hide_column("notes")`. |
| `show_column(column_key)` | Shows a column and returns `None`. Example `table.show_column("notes")`. |
| `get_column_keys(*, visible=False)` | Returns column keys in current visual order. Use `visible=True` to omit hidden columns. |
| `is_column_visible(column_key)` | Returns whether the column is shown. |
| `get_column_width(column_key)` | Returns the width in logical pixels. For a hidden column this is the stored width. |
| `set_column_stretch(column_key, enabled=True)` | Enables stretch even for a fixed column. Disabling stretch makes a stretched column manually resizable at its current width. |
| `set_stretch_columns(enabled=True)` | Enables stretch for all non-fixed columns, including hidden ones, or releases all stretched columns for manual resizing. Fixed widths stay fixed. |
| `reset_column_layout()` | Restores the original order, visibility and sizing, including the constructor's stretch settings. |
| `set_column_width(column_key, width)` | Sets a fixed width in logical pixels at or above the minimum. Returns `None`. Example `table.set_column_width("status", 160)`. |
| `set_column_delegate(column_key, factory)` | Installs a delegate created by `factory(view)` for this column. Pass `None` to use the built-in delegate again. |
| `get_column_layout()` | Returns a JSON-compatible version 1 snapshot of visual order, sizing, widths and visibility keyed by column key. |
| `restore_column_layout(layout)` | Restores known keys in saved order and appends new columns in their current order. Widths respect current minimums. Stretched columns share the current viewport. Store the snapshot in your application. |
| `set_theme(theme)` | Applies a theme name or `ThemeConfig` while keeping the current model and state. Returns `None`. Example `table.set_theme("dark")`. |
| `export_csv(path, *, scope="all", include_hidden=False)` | Writes UTF-8 CSV with headings and raw values. Accepts a string or path-like object. Returns `None`. Example `table.export_csv("jobs.csv", scope="visible")`. |
| `export_excel(path, *, scope="all", include_hidden=False)` | Writes an XLSX workbook using the `excel` extra. Accepts the same path and scope arguments as CSV. Returns `None`. Example `table.export_excel("jobs.xlsx", include_hidden=True)`. |
| `get_export_snapshot(*, scope="all", include_hidden=False)` | Copies headings and raw cells into an `ExportSnapshot`. Pass it to a worker and call `write_csv(path)` or `write_excel(path)`. Both accept `cancelled=event.is_set` and raise `concurrent.futures.CancelledError` when cancelled. |

Exports include configured columns in definition order. By default they
contain only shown columns. Both formats accept `"all"` for source-order rows
and `"visible"` for matching rows in display order. CSV writes missing values
as empty fields. XLSX writes timezone-aware datetimes as ISO text and applies
Excel's numeric precision to numeric cells. Excel text cells are literal.
On success the destination file is replaced.

Unknown column keys or row IDs raise `KeyError`. Unsupported settings and
invalid rows raise `TypeError` or `ValueError`. File errors propagate as OS or
writer errors. An unavailable Excel dependency raises `ImportError`.

### Importing records

`import_csv(path, *, mapping=None, delimiter=",")` reads a UTF-8 file
with an optional byte order mark. `import_excel(path, *, mapping=None,
sheet=None)` reads the active sheet or a named sheet with the optional
`excel` extra. Both synchronously validate and append the file, then
return a list of IDs in input order. Imported rows are pending insertions.

Supply a mapping from input headings to distinct column keys or the row
key. Omitted headings in an explicit mapping are ignored. By default,
headings must match a key or unique title. `ImportValidationError` is a
`ValueError` with an `errors` tuple of row diagnostics. See the
[file guide](files-and-export.md) for examples and failure handling.

### Table controls and tools

- `ribbon` is an ordered tuple. `set_ribbon(items)` validates the full sequence.
  `add_ribbon_item(item)` appends an absent item and `remove_ribbon_item(item)`
  hides one. Search text, filters and panel state persist. Find targets the
  search field only while present. `column_menu=False` disables header actions
  independently. Narrow layouts move secondary actions to an overflow menu.
- `ThemeConfig(status_text=..., separators=False)` customises footer text and
  horizontal dividers. Density remains a host setting.
- `search_async(text)` returns a daemon thread. A Qt timer prepares bounded
  immutable text batches on the GUI thread. The worker matches the text.
  Keep processing Qt events until `search_finished(text, count)`. Calling
  `cancel_search()`, newer searches and data changes discard stale results.
  The ribbon uses this path from 10,000 rows for non-empty searches.
- `bind_settings(settings, key)` restores a JSON view from a `QSettings`
  instance and enables automatic saving. Returns `True` if a saved view
  existed. Bind once with a nonblank key. `save_settings()` flushes the
  current state immediately. See [saved preferences](editing-workflows.md#remember-a-view).
- `set_filters(expressions)` accepts a single expression or a sequence.
  `Filter(key, op, value, maximum=None)` supports `exact`, `contains`, `in`,
  `range`, `null` (boolean) and `last_days` (positive integer including today).
  Nest expressions with `FilterGroup("and", items)` or `FilterGroup("or", items)`.
  The header menu lists distinct choices and relative dates. Filter chips
  remove individual expressions while retaining search.
- `set_sort([("status", True), ("value", False)])` sorts by increasing priority
  number, breaking ties by insertion order. `get_view_state()` and
  `restore_view_state(state)` round-trip a version 1 layout, applied query,
  predicates and sort list. Dates, datetimes and decimals use typed JSON values.
- `aggregate(key, operation="sum", scope="matching")` supports `sum`, `average`
  and non-null `count` across `all`, `matching` or `selected` rows. Numeric
  operations skip booleans and non-finite numbers. An empty average is `None`.
  `show_total(key, scope="matching")` labels the footer sum. Use `None` to hide it.
- `group_by(key, subtotal=None)` opens expandable matching groups above the
  table. Activate a detail to select its source record. Pass `None` to close.
  `freeze_columns(count)` pins leading visible columns. Zero unpins them.
  `auto_fit(sample_size=100, maximum=500)` estimates fixed widths in pixels.
- `add_toolbar_action(label, callback)` and `add_row_action(label, callback)`
  pass selected IDs in displayed order. `print_table(printer, scope="visible")`
  and `export_pdf(path, scope="visible")` paginate formatted visible columns
  with repeated headings. Use `scope="all"` for source-order rows.

### Query-backed tables

```python
source = SQLiteSource(connect, "invoice", {"id": "id", "status": "status"}, row_key="id")
table = DataTable(columns=["id", "status"], row_key="id", ribbon=["columns"], sortable=False)
pages = PageController(table, source, page_size=100, cache_pages=3)
pages.show_pagination([25, 50, 100])
pages.load(PageRequest(size=100, filters=(Filter("status", "exact", "Due"),)))
```

Implement `DataSource.fetch_page(request, cancelled)` to return
`Page(rows, count, totals)` or raise an exception. Use stable, unique ID
tie-breakers. `PageRequest(page=0, size=100, search="", filters=(), sort=(),
totals=())` describes global scope. The SQLite adapter binds values, maps
allowed keys to simple field names, searches raw representations with Unicode
case folding and sums requested fields. SQLite native comparison, null and
numeric rules apply. Other providers can implement their own translation.
See [SQLAlchemy, REST and repository examples](../examples/page_sources.py).

`pages.show_pagination(page_sizes=(25, 50, 100, 250), *, show_navigation=True,
show_count=True, show_refresh=False)` configures Previous, Next, the size
picker, the page and row counts, and an optional Refresh button. The current
size is included automatically. Pass `page_sizes=None` to hide the picker.
`hide_pagination()` removes the controls from view. A size
change loads page zero. The last successful query stays active on failure
or cancellation. Each page must provide the expected row count for its
offset, limit and reported count. Matching exports also reject a change
in the number of matches between pages and leave the previous file in place.

Use `pages.load(request, on_error=...)`, `go_to(page)`, `cancel()` and
`refresh()`. The controller rejects navigation with unsaved changes.
`page_changed(page)` supplies the matching count and totals. Cache entries
are bounded by page count and discarded on query changes and refresh.
Selection, local filters, sorting, row counts and bulk edits on `DataTable`
apply to the loaded page. Selection clears on navigation. For a global query
use a new request. For all-matching bulk work, consume
`iter_matching(source, request, cancelled)` in a worker. Use a consistent
database snapshot if the underlying records may change during traversal.

`pages.export_csv(path, scope=...)` requires `"page"`, `"selected"` or
`"matching"`. Matching streams from page zero on a worker using raw source
fields. It uses the last successfully loaded query. A new controller starts
with all rows. Once a search or filter is requested, a matching export
raises `ValueError` if no page has yet loaded successfully.
The other scopes capture current records before writing. All three
use visible columns. `export_progress(count)` reports processed rows and
`export_finished(error)` supplies `None` on success. `cancel_export()`
keeps the previous destination intact.

### Signals

| Signal | Arguments and timing |
| --- | --- |
| `cell_clicked`, `cell_double_clicked`, `action_triggered` | Stable `(row_id, column_key)`. |
| `changes_changed` | `(count,)` after the distinct pending row count changes, including accept and revert. |
| `search_finished` | `(text, count)` after applying an asynchronous search, including active filters. |
| `data_edited` | Same arguments as `data_changed` for user edits and paste, including derived values. |
| `load_progress`, `load_completed`, `load_conflict` | Incremental count, final count or conflict exception respectively. |
| `row_clicked` | `(row_id, row)` after a click on a cell. |
| `row_double_clicked` | `(row_id, row)` after a double-click on a cell. |
| `selection_changed` | `(ids, rows)` when selected membership changes. Lists are in current display order. |
| `selection_ids_changed` | `(ids,)` when selected membership changes. Use this to avoid copying selected records. |
| `data_changed` | `(row_id, field_key, old_value, new_value)` once per changed field after an edit or programmatic update, including `set_cell()` and `update_selected_rows()`. A previously missing field reports `None` as its old value. |
| `edit_rejected` | `(row_id, column_key, message)` when a cell edit fails validation. The stored value stays intact and the editor keeps the attempted input. |

The following signals belong to `PageController` instances.

| Signal | Arguments and timing |
| --- | --- |
| `page_changed` | `(page,)` once the new request, page and table contents are available. Read `page.count` and `page.totals` for the matching query. |
| `export_progress` | `(count,)` cumulative rows processed, reported at page boundaries and after a final partial batch. |
| `export_finished` | `(error,)` with `None` on success or the exception, including `CancelledError` on cancellation. |

```python
table.data_changed.connect(lambda ident, key, old, new: print(ident, key, old, new))
```

Call table methods on the GUI thread. Listen to `data_changed` and use
`get_row(row_id)` to refresh details when a selected record changes. Defer any
further model mutation from inside a signal handler with
`QTimer.singleShot(0, callback)`.

### Public types

The package exports `RowId`, `RowInput`, `RowData`, `ColumnLayout` and
`ExportSnapshot` for typed integrations. Use `Changes` for the pending
record maps, `RibbonItem` and `DEFAULT_RIBBON` for ribbon configuration,
`Expression` for a filter or group and `DataSource`, `Page` and
`PageRequest` to implement providers.

[ColumnConfig, BadgeStyle and ThemeConfig](customisation.md)
