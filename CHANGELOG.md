# Changelog

## 2.0.0

Version 2.0 adds spreadsheet editing, query-backed tables and transaction
support for applications that save changes. Review the
[upgrade guide](https://harry-g25.github.io/QtDataTable/#migration)
for ribbon defaults, conflict handling and keyboard bindings.

- Keep page navigation and matching exports on the last successful query.
  Prevent a failed first filtered query from exporting every row.
  Reject incomplete pages and changing export counts before replacing a CSV.
- Batch async search preparation, load group details on expansion, refresh
  live badge choices and add searchable long header filter lists.
- Add optional pagination controls, automatic QSettings views, unsaved counts,
  keyboard shortcut overrides, cell selection and undoable find and replace.
- Import CSV and XLSX files with heading mapping and row diagnostics.
- Load JSON from HTTP APIs with `load_api()` or reusable `JsonApiSource`.
  Map nested records on a worker and repeat requests with `refresh()`.
- Browse paginated JSON APIs with `load_paged_api()`. Discover response
  arrays and totals, request pages on demand, and customise the endpoint
  parameters, page cache and controls.
- Generate a searchable manual with 19 guides, an API index, release notes
  and 13 examples. Test the published walkthroughs and add coverage reports
  and performance budgets.

- Add an ordered, configurable ribbon with Search, Filters and Columns by
  default. Use `ribbon=[]` to hide all three. Refresh the two themes, system
  palette, footer, menus, badges, editors and compact spacing.
- Protect local edits from delayed loads. Add keyed sync, cancellable
  incremental loading, DB-API cursor iteration and count-only completion.
- Add configurable search columns and cache budget, snapshot-based background
  matching, faster date formatting, row copies and scattered sorted deletions.
- Add choices, foreign key labels, computed fields, row-aware validation,
  styling rules, actions, typed cell displays, undo, redo and rectangular paste.
- Track pending changes, accept or revert them and display save errors.
  Add SQL load and refresh, optional dataframe adapters and an SQLite
  invoice example with transactional version checks.
- Add nested predicates, distinct header filters, saved views, multi-key
  sorting, scoped aggregates, expandable groups, frozen columns, sampled
  sizing, localised display, custom actions and print/PDF support.
- Add a page provider protocol, SQLite implementation, bounded cache and
  cancellable streaming CSV export for complete queries.
- Extend CI to macOS and Linux and record comparable benchmark results.

- Add table-wide column stretching, runtime sizing controls, header actions
  and a reset to the original column layout.
- Add cell and column access, matching ID lookup, batch selection and actions,
  scrolling by ID and a combined search and filter reset.
- Extend the column builder with sizing, search, filter and editing options.

## 1.0.0

- Reuse a stable sorted order when clearing filters and cache repeated search
  text within a bounded memory budget. Reduce full-row selection overhead.
- Add ID lookup and enumeration, atomic bulk edits and deletions, null and
  range filters, and a selection signal that carries only IDs.
- Apply header font changes on the first theme update. Add density presets,
  system palette support, stronger focus feedback and disabled control styling.
- Keep invalid edits open with feedback for correction. Add optional column
  formatters, validators and per-column delegates.
- Add table actions, selected-row copy, saved column layouts, narrower filter
  controls and distinct empty, filtered, loading and error messages.
- Guard GUI-thread access and add cancellable export snapshots and a worker
  fetch example. Expand the benchmark and compatibility checks.

## 0.1.0

- Added the PySide6 `DataTable` widget with positional and mapping data,
  stable row IDs, batch updates, sorting, search, and column filters.
- Added full-row selection, interaction signals, typed display formats,
  and delegate-painted status badges.
- Added validated cell editing, light and dark themes, custom appearance,
  UTF-8 CSV export, and optional XLSX export.
- Added six example apps, developer documentation, model consistency tests,
  and a reproducible 100- to 50,000-row benchmark.
