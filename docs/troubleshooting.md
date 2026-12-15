# Troubleshooting

Begin with the smallest table that reproduces the problem. Compare the
source count, visible count, selected IDs and pending changes before
changing the data.

```python
print("Source rows", table.row_count())
print("Matching rows", table.row_count(visible=True))
print("Selected IDs", table.get_selected_ids())
print("Pending rows", table.pending_count())
print("Applied view", table.get_view_state())
```

## Startup and display

| Symptom | Check or fix |
| --- | --- |
| A new method is missing | Check the active interpreter and package path in the [migration guide](migration.md). Restart the process after upgrading. |
| A widget fails at startup | Create one `QApplication` before constructing widgets. Keep references to the application and top-level window. |
| A table has records but appears empty | Compare source and matching counts. Try `clear_search_and_filters()`, then `reset_column_layout()`. Check for a restored view. |
| All rows appear in a single field after import | Match the CSV delimiter to the file. Check that the first row contains separate headings. |
| A long value is clipped | Hover for the formatted tooltip, stretch a field or call `auto_fit(sample_size=200)`. Multiline cells need a larger row height. |
| A custom colour is ignored | Check selection, hover, cell and row rules in that order. Check the active theme and your application's stylesheet. |
| A filter choice disappears | Free-form badge choices reflect current source data. Use `.choices()` for a fixed list. An active chip can still filter to zero matches. |

## Editing and saved state

| Symptom | Check or fix |
| --- | --- |
| Numbers sort as text | Convert strings at the source or with SQL converters. Declaring the display type alone preserves raw data. |
| Editing seems to move or remove a row | An updated sort key can move a record. An updated predicate can hide it. Inspect `get_row(id)` before clearing filters. |
| Paste fails without inserting any values | Check the current cell, available visible rows, hidden fields and read-only or required columns. Paste unformatted TSV, including decimal points and ISO dates. |
| An edit remains marked after saving | Call `accept_changes()` once the transaction commits. On failure, leave the edits pending for correction. |
| Undo is unavailable | Structural changes, replacement, sync, accept and revert clear the undo history. Use `revert_changes()` to recover the whole accepted baseline. |
| Settings fail to load after renaming columns | Inspect the stored JSON for outdated filters or sort keys. Migrate it or bind a new key. Preserve the old value until you have verified the replacement. |

## Loading, paging and exports

| Symptom | Check or fix |
| --- | --- |
| The GUI stops responding while loading | Never join a worker from the GUI event loop. Use completion signals. Keep custom formatters short. |
| A refresh reports a conflict | Check `get_changes()`. Save or revert first, then refresh. Do not automatically retry with replacement. |
| An API call reports a missing key or invalid array | Compare `rows_path` with the response envelope. Use a list of keys for literal names containing dots. |
| API data needs conversion | Use `map_row` to flatten the object and convert numeric or date strings before validation. Read the exception cause for conversion errors. |
| A load callback never runs | Cancelled, superseded and silently discarded requests suppress callbacks. Check the conflict policy and widget lifetime. |
| The pager is disabled | Load the first page and resolve pending edits. Wait for delivery before navigating. |
| A report contains only one page | `table.export_csv()` sees the local model. Use `pages.export_csv(path, scope="matching")` for the committed global query. |
| A matching export asks me to load a page | Wait for `page_changed` after the first filtered query. If the request failed or was cancelled, retry it before exporting. |
| A provider reports the wrong page length | Check offset calculation, backend row limits and the filtered count. Ensure a deterministic sort with a unique tie-breaker. |
| Excel support is unavailable | Install the `excel` extra in the same environment that runs the app. Use XLSX workbooks with literal data cells for imports. |

## Report a reproducible issue

Include the Python, PySide6 and QtDataTable versions, operating system,
display scaling and Qt platform. Provide a short runnable example with
invented records that retain the original types and ordering. Include
the steps, expected result, actual result and any Qt warnings. Remove
private data, database credentials and customer search terms before
sharing logs or saved views.
