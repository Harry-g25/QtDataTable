# Migration

This manual covers QtDataTable 2.0. Check the version and the
import path before investigating a missing method.

```sh
python -c "from importlib.metadata import version; import qtdatatable; print(version('QtDataTable'), qtdatatable.__file__)"
```

## Upgrade from 1.0

Keep the existing environment available while you try version 2.0 with a
copy of your data. In the new environment, install the same optional extras
as your application uses. For an application that reads workbooks, run
`python -m pip install --upgrade "QtDataTable[excel]==2.0.0"`.
For a source checkout, use `python -m pip install -e ".[excel]"` after
switching revisions to refresh the installed version metadata.
Restart the process and check the version and import path again.

| Existing code or expectation | What to check in 2.0 |
| --- | --- |
| Default search bar with a header menu | Search, Filters and Columns now appear in the ribbon. Pass `ribbon=["search"]` for a search-only layout. |
| `filterable=False` | Hides the ribbon filter editor. Use `.no_filter()` on fields that should reject predicates. Explicit `ribbon` takes precedence over toolbar defaults. |
| Column names, mappings or `TableColumn` | Continue using them. Adopt the fluent `Column` builder one field at a time. Keep keys unchanged for saved layouts. |
| A saved version 1 column layout | Continue with `restore_column_layout()`. To include sort, predicates and search, save a separate `get_view_state()` payload. |
| `data_changed` listener used for saving | It also receives programmatic changes. Use `data_edited` for interactive edits, or persist `get_changes()` after review. |
| `load_async()` always overwrites the table | Edits after launch now take precedence. Use `conflict_policy="report"` to surface conflicts. Allow replacement only after resolving unsaved work. |
| Global sorting or selection in a paged app | Local table operations apply to one page. Send a `PageRequest` for a new global query. |
| Application keyboard shortcuts | Check the table bindings for paste, undo, redo and replace. Use `set_shortcut(action, None)` to release a binding. |

### Keep a familiar layout

```python
from qtdatatable import Column, DataTable

table = DataTable(
    columns=["reference", Column("amount").currency()],
    row_key="reference",
    ribbon=["search"],
    column_menu=True,
    show_changes=False,
)
```

Set `ribbon=[]` for embedded tables with their own controls. Call
`set_ribbon()` later to change the layout without clearing applied filters.

## Verify an upgrade

1. Load real-shaped data including missing dates, leading-zero IDs and
   decimal amounts. Verify formatting, sorting and exported values.
2. Select a record, reorder the table, and update it by ID. Verify the
   detail form still references the intended record.
3. Edit while a request is pending. Verify the chosen conflict policy
   and the ability to retry after a save failure.
4. Restore an old layout with a removed column and a newly added column.
   Migrate any filters or sorts that refer to removed keys.
5. Test keyboard navigation, both themes, high display scaling and your
   smallest supported window. See the [manual checks](getting-started.md#manual-gui-checks).

For Tk applications, start with [migrating from CTkDataTable](getting-started.md#migrate-from-ctkdatatable).
