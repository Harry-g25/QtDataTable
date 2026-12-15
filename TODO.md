# QtDataTable roadmap

This is a working checklist. The release groupings and new API names are proposals.
Check an item when its implementation, tests and relevant documentation are complete.

[Appearance checklist](#table-appearance) · [Interactive widget preview](#interactive-widget-preview) · [Qt previews](#qt-previews) · [Release checks](#release-checks)

## Workflows and documentation · 15 December 2026

- [x] Keep matching exports on the last successful query. Reject incomplete
  pages, changing counts and unintentional unfiltered exports after a failed
  first search. Add [pagination controls](examples/pagination.py).
- [x] Batch background search preparation, defer group details, search long
  value lists and refresh badge choices after data changes.
- [x] Add [spreadsheet editing](examples/spreadsheet.py), mapped file imports,
  undoable replacement, pending counts, shortcuts and saved view preferences.
- [x] Generate the [searchable manual](docs/index.html) from 18 guides, the
  public API, release notes and 12 example files. Test the walkthroughs,
  API defaults, PyPI links and 11 runnable apps.
- [x] Add CI coverage reports, documentation checks and [benchmark budgets](docs/benchmarks.md).

On macOS, 204 tests passed with 94% package coverage, plus three preview
tests and 34 checks at 2× scale. The 10,000-row performance checks passed.
The new APIs are included in the 2.0.0 release build. See the [migration guide](docs/migration.md).

## Verification · 14 December 2026

The checked work is in the working tree. Release numbers remain proposals.
The [API reference](docs/api-reference.md) describes the implemented names
and defaults. Run the [job register](examples/business_table.py) for the
integrated ribbon or the [SQLite example](examples/sqlite_invoices.py) for
transactional saving.

- 173 tests passed on macOS with the optional dataframe and SQLAlchemy
  dependencies. The three standalone preview tests also passed.
- 51 checks passed at 2× scale. Native macOS keyboard and header smoke tests
  passed. Windows and Linux coverage is configured in CI.
- Ruff, formatting and strict mypy checks passed for the package and examples.
- [Benchmarks](docs/benchmarks.md) record the 10,000-row comparison and
  a 100,000-row sample with badges and progress bars.

## 1.1 · Responsiveness and data integrity

### Protect edits during refresh

- [x] Reproduce a pending load overwriting a newer local edit in a regression test. Cover inserts, deletions and failed loads too.
- [x] Track data revisions separately from load requests. Provide a conflict policy that can keep local changes, report conflicts or explicitly replace them.
- [x] Add `sync_rows()` to reconcile records by stable ID, optionally remove missing records from complete snapshots, and preserve selection and scroll position.

### Search, memory and model updates

- [x] Use a fast ISO path for default dates where output is equivalent. Test custom formats, mixed values, datetimes and early years.
- [x] Skip duplicate formatting when raw and displayed search text match. Retain formatted currency, dates, badge labels and custom formatter matches.
- [x] Cache repeated formatted values such as dates and statuses where safe. Test invalidation after edits, removals, locale changes and resets.
- [x] Make the existing 32 MiB search cache budget configurable, including a way to disable it.
- [x] Add a table-level `search_columns` option alongside per-column `.no_search()`.
- [x] Explore cancellable background search on immutable snapshots. Discard stale results before updating Qt on the GUI thread.
- [x] Optimise row copies for known immutable scalar values. Keep independent snapshots for mutable metadata, custom IDs and subclasses.
- [x] Reduce repeated sorted-position rebuilds during scattered deletions. Preserve incremental Qt notifications, persistent indexes and correct lookups during each removal.

### Background loading

- [x] Add `iter_rows_from_cursor()` using `fetchmany()`, retaining column-name validation, raw values and caller-owned cursor lifetime.
- [x] Prepare plain Python records in the worker and avoid redundant intermediate lists. Keep model changes on the GUI thread.
- [x] Offer optional incremental loading with configurable batch size, bounded buffering, progress reporting and cancellation. Keep atomic replacement as the default.
- [x] Provide a lightweight completion notification with a row count. Preserve the existing `on_success(rows)` snapshot contract.

### Quality and maintenance

- [x] Make editor tests portable across F2 and Return key behaviour. Use available fonts and keep Qt model warnings visible.
- [x] Extend Windows CI with macOS and Linux coverage. Include native keyboard and header checks where practical.
- [x] Extend the benchmark harness to measure cold and warm searches, memory, GUI stalls during loads, snapshot copies and scattered deletions. Compare like-for-like runs across releases.
- [x] Extract filter controls, loading coordination, selection and menu construction from `table.py` into private components. Keep `DataTable` as the owner and public entry point.

## 1.2 · Column definitions and editing

- [x] Lead the documentation with the fluent `Column` builder. Keep strings, mappings, `ColumnConfig` and `TableColumn` compatible.
- [x] Improve autocomplete with typed configuration objects, filter expressions and data source protocols.
- [x] Add `.choices()` for restricted values and `.lookup()` for foreign keys. Define how labels and stored IDs behave in editors, filters, sorting, copy and export.
- [x] Add read-only `.computed()` columns with explicit dependencies. Recalculate affected values after edits and support sorting, filtering and export.
- [x] Add cell and row conditional formatting rules with clear precedence for selection, hover, focus and validation errors.
- [x] Add row-aware validation and reusable required, minimum, maximum and maximum-length checks.
- [x] Add progress and checkbox columns with keyboard and accessible text support.
- [x] Add action buttons, links and icons that identify the record by stable ID.
- [x] Add multiline text, durations, tags and image thumbnails. Use delegates and create editors only while editing.
- [x] Add cell-level click and double-click signals carrying the row ID and column key.
- [x] Distinguish user edits from programmatic updates without breaking `data_changed`.
- [x] Add undo and redo for single edits and grouped changes.
- [x] Support pasting rectangular spreadsheet data with validation before committing the batch.

## 1.3 · Database integration and saving

- [x] Add `load_sql()` with a connection factory, bound query parameters and worker-owned database resources. Keep DB-API drivers optional.
- [x] Add `refresh()` for the last query, with cancellation, loading feedback, error handling and protection for unsaved changes.
- [x] Add `DataTable.from_query()` with cursor-derived columns, readable titles, exclusions and explicit overrides. Preserve undisplayed primary keys as metadata.
- [x] Infer types only when reliable. Support explicit converters for database strings, dates, decimals, booleans and null values.
- [x] Track original values, changed fields, inserted rows and deleted records by ID. Expose `has_changes()`, `get_changes()` and per-operation row getters.
- [x] Add `accept_changes()` and `revert_changes()` with clear handling of inserted and deleted records.
- [x] Show modified cells, row validation errors and save failures. Keep pending edits available for correction or retry.
- [x] Demonstrate transactional batch saves and optimistic concurrency using record versions. Accept changes only after a successful commit.
- [x] Build a runnable SQLite example with customers, invoices, foreign keys, editing, validation, filtering, saving and export.
- [x] Provide optional pandas and Polars adapters with documented conversion of missing values and scalar types.

## 1.4 · Advanced filtering and table tools

- [x] Add `set_filters()` to validate and apply multiple typed predicates in one pass. Support membership, ranges, text, null checks and nested AND/OR groups.
- [x] Add multi-select and distinct-value header filters, date pickers and relative date ranges.
- [x] Display active filters as individually removable chips, with a clear-all action.
- [x] Add stable multi-column sorting with visible direction and priority indicators.
- [x] Add versioned `get_view_state()` and `restore_view_state()` for saved views, extending the existing layout snapshot with search, filters and sorting.
- [x] Add totals, averages and counts for all, matching and selected rows.
- [x] Support grouping, subtotals and expandable detail rows.
- [x] Add row context menus and custom toolbar actions that work with the current selection.
- [x] Add frozen columns and sampled auto-fit sizing for wide tables.
- [x] Offer a loading overlay while retaining existing rows and cancellation controls.
- [x] Localise dates, numbers, currencies and interface text.
- [x] Add print and PDF output with repeating headers and pagination.

## 2.0 · Query-backed tables

- [x] Define a reusable `DataSource` interface for page requests, search, typed filters, sort keys, totals, errors and cancellation. Preserve the in-memory API.
- [x] Add configurable page sizes and bounded page caching. Keep ordering deterministic across pages with a stable ID tie-breaker.
- [x] Translate supported filters, global search and sorting at the database. Bind values and map public keys to allowed query fields.
- [x] Define selection, row counts, refresh and bulk actions across loaded pages and all matching records.
- [x] Stream full query exports from a worker with progress and cancellation. Make the export scope explicit.
- [x] Provide examples for SQLAlchemy, REST APIs and custom repositories using the same interface.

## Table appearance

Use one modern appearance. The host application chooses the theme and whether to use
compact spacing. Keep theme and density controls off the ribbon. Preserve existing
theme overrides and density values.

### Ribbon configuration

- [x] Demonstrate the configurable ribbon in the [interactive preview](#interactive-widget-preview).
- [x] Integrate the ordered `ribbon` setting into `DataTable`. Allow any subset of Search, Filters and Columns, including an empty ribbon with no reserved space.
- [x] Support runtime changes with `set_ribbon()`, `add_ribbon_item()` and `remove_ribbon_item()`. Validate names and duplicates before changing the layout.
- [x] Preserve search text, applied filters, panel state, selection and sort order when controls are removed and restored. Disable the Find shortcut while Search is absent.
- [x] Keep the column chooser independent of the header context menu and the search and filter methods usable without their controls.

### First pass · Individual controls

- [x] Replace the shared styling for line edits, dropdowns and push buttons in `themes.py` with separate control rules. Share font metrics, spacing, icon sizes, colours and corner radii.
- [x] Give search a leading magnifier, a contextual clear button and the platform Find shortcut. Reserve the same space for both empty and filled states.
- [x] Style the closed dropdown and its open list together. Use a simple chevron, generous item padding, a tick for the current choice and a separate hover highlight.
- [x] Give each filter a persistent label. Use constrained choices for statuses and booleans and keep units visible beside numeric input.
- [x] Make Apply the primary action. Use a quieter Reset button, outline secondary actions and show distinct hover, pressed, open, focus and disabled states.
- [x] Keep validation feedback next to the field that needs correction. Retain the attempted value, provide an accessible description and use text alongside the error colour.
- [x] Use consistent check marks, grouping and spacing in the column picker and header menu. Keep keyboard access, Escape dismissal and the last visible column safeguard.
- [x] Keep inline editors aligned with the displayed value. Fit the focus outline inside the row and give boolean or choice editors the same dropdown treatment as filters.
- [x] Use a rounded scrollbar thumb with a wider interactive area. Check hover, drag and system contrast settings.
- [x] In compact mode, reduce control height, padding and row spacing together while retaining readable type, usable targets and the current table state.

### Second pass · Readability

- [x] Give status and count labels explicit theme colours in `themes.py`. The current dark preview shows black footer text on navy. Check ready, loading, error and disabled states after switching themes.
- [x] Align column headings with their values. Share horizontal insets between the header and delegate, right-align amounts and use tabular digits where available.
- [x] Put the sort arrow beside the active heading and reserve space for it. Keep the label legible in narrow columns, with large fonts and in right-to-left layouts.
- [x] Offer subtle horizontal separators and short header dividers. Keep alternating rows available and use a single outer border.
- [x] Make the primary field, such as customer name, slightly heavier. Keep reference numbers readable with less emphasis.
- [x] Give selected rows a tinted fill and a leading accent line. Keep keyboard focus visible on the current cell and distinguish it from selection and hover.
- [x] Use theme-specific foregrounds and backgrounds for badges. Keep the text label, and check contrast on selected rows in both themes.

### Third pass · Layout and feedback

- [x] By default, group Search and Filters on the left and Columns on the right. Follow the developer's configured order and let users expand the filter editor on demand.
- [x] Show the field and value of each active filter even when its editor is closed. On narrow tables, move secondary controls into an overflow menu and retain keyboard access.
- [x] Draw a slim progress bar beside the numeric percentage. Keep the percentage readable at small widths and available to assistive technology.
- [x] Place matching and selected counts together in the footer. Label totals by scope so users can tell whether a selection changes the sum.
- [x] Distinguish empty data, no matches, loading and failure. When one filter blocks a search, offer to clear just that filter while retaining the search.
- [x] Share theme settings across the toolbar, header, cells, editors, menus and footer. Respect the system palette.
- [x] Check light, dark and system modes with long values, narrow windows, high DPI, keyboard navigation and editing. Benchmark scrolling with badges and progress bars enabled.

## Release checks

- [x] Keep the `src` layout, source-model row identity and correct proxy index mapping. Validate batches before notifying Qt and mutate widgets and models on the GUI thread.
- [x] Update public docstrings, API reference, examples, tests and changelog together.
- [x] Run `python -m pytest`, `ruff check .`, `ruff format --check .` and `mypy`. Check example typing with `mypy examples`.
- [x] For sorting, filtering or rendering changes, run the [benchmark harness](docs/benchmarks.md) and record the environment and comparable results.

## Interactive widget preview

The [PySide6 design preview](docs/previews/widgets.py) uses local controls and a
status delegate. It runs on sample jobs and keeps edits in memory. For the
integrated widget and its current appearance, run the
[job register](examples/business_table.py).

Run the preview from the project root in an environment with this checkout installed.
The default ribbon contains Search, Filters and Columns. The host sets the palette
and spacing separately. These options apply to the preview.

```sh
python docs/previews/widgets.py
python docs/previews/widgets.py --ribbon search columns
python docs/previews/widgets.py --theme dark --compact --ribbon search
python docs/previews/widgets.py --ribbon
```

The last command hides the whole ribbon. In Python, configure the preview when
creating it or change the controls while it is open.

```python
preview = WidgetPreview(assets, theme="light", compact=True, ribbon=["search", "columns"])
preview.add_ribbon_item("filters")
preview.remove_ribbon_item("columns")
preview.set_ribbon(["filters", "search"])
preview.set_ribbon([])
```

Removing a control keeps its current values. For example, hiding Filters also
hides its panel and leaves the applied filters in effect. Adding Filters again
restores the panel's previous open or closed state.

![Compact table with the entire ribbon hidden](docs/previews/widgets-bare.png)

**Search and filters** share a common height. The Find shortcut focuses search.
The shortcut hint turns into a clear button as you type. Try opening the
[status dropdown](docs/previews/widgets-choices.png), then applying a minimum value.

![Search and labelled filters with a focused amount field](docs/previews/widgets-filters.png)

**Compact** reduces the controls from 38 to 32 logical pixels and rows from 44 to 34
in the demo. Enter a negative minimum to see feedback without losing the current results.

![Compact controls in dark mode with an invalid minimum value](docs/previews/widgets-compact.png)

**Inline editing** uses the same status options, markers and check mark as the filter.
Double-click Status, Approved or Job value to edit. Try the
[Columns-only ribbon](docs/previews/widgets-columns.png) to hide fields or restore the layout.
The example below uses a Search-only ribbon.

![Job status dropdown opened inside a compact table row](docs/previews/widgets-editor.png)

## Qt previews

These are static Qt captures of the job register with extra sample records. The proposed controls
and rendering were prototyped outside the library. Both full-size views use the same nine jobs,
sort order, selection and 1,060 × 534 logical pixel area. Both use the default ribbon.

| View | Current widget | Proposed appearance |
| --- | --- | --- |
| Light | [Current light](docs/previews/current-light.png) | [Light preview](docs/previews/proposed-light.png) |
| Dark | [Current dark](docs/previews/current-dark.png) | [Dark preview](docs/previews/proposed-dark.png) |

**Compact view** shows three matching jobs. The total covers all three, including the selected job.

![Compact job register with one active filter and a filtered total](docs/previews/proposed-compact.png)

**Narrow view** shows how to clear the status filter while keeping the customer search.

<img src="docs/previews/proposed-no-matches.png" alt="No jobs for Afon match In Progress, with a Clear status filter action" width="620">
