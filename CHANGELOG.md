# Changelog

## Unreleased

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
