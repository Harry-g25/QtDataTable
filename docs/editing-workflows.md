# Editing workflows

Run `python examples/spreadsheet.py` for a stock sheet with editable cells,
a file picker, saved preferences and an unsaved count. The example keeps
stock in memory. Its view preferences persist when you close the window.

![Stock sheet with a selected rectangle and two unsaved rows](assets/stock.png)

## Select and paste a rectangle

```python
from qtdatatable import Column, DataTable

stock = DataTable(
    columns=[
        Column("part").title("Part").editable().required(),
        Column("location").title("Location").editable(),
        Column("qty").title("Quantity").integer().editable().minimum(0),
    ],
    data=[
        {"sku": "B1", "part": "Bearing", "location": "A", "qty": 6},
        {"sku": "S2", "part": "Seal", "location": "B", "qty": 8},
    ],
    row_key="sku",
    selection_mode="cells",
    show_changes=True,
)
stock.select_cells("B1", "location", "S2", "qty")
stock.paste("Rack A\t12\nRack C\t4")
assert stock.get_column_values("qty") == [12, 4]
assert stock.pending_count() == 2
stock.copy_selected_cells(formatted=False)
stock.undo()
assert stock.pending_count() == 0
```

Drag over cells or extend the selection with Shift and the arrow keys.
Programmatic selection takes the IDs and keys of opposite corners. Paste
starts at the current cell, which `select_cells()` sets to the top left.
Both operations follow visual column order and skip hidden fields.
Choose raw copy for a round trip through typed editors. Displayed currency
symbols and numeric grouping separators are for readers.

Delete sets selected visible cells to `None`. If any selected cell is
read-only or required, the entire clear fails. A failed paste works the
same way. Use `get_selected_cells()` for individual coordinates.
`get_selected_ids()`, row actions and selected aggregates operate on each
row touched by the selection once.

## Choose validation rules

| Input path | What the table checks |
| --- | --- |
| Constructor, `set_data`, `add_rows`, `sync_rows` | Row shape, identity, scalar cells, choices and computed fields |
| `set_cell` or `update_rows` | Raw values, immutable keys, choices and computed dependencies |
| Editors, paste, clear and replace | Edit permission, parsing, formatting, field checks and candidate-row rules on edited fields |
| CSV and XLSX imports | Heading mapping, typed conversion, field checks, computed values, row rules and unique IDs for the whole append |

A row validator receives a copy of the proposed record with all the
batch's field changes for that record already applied. Attach a shared
rule to each field that can invalidate the relationship.

```python
def check_dates(value, row):
    start, end = row.get("start"), row.get("end")
    if start and end and end < start:
        return "End date must be on or after start date"
    return None


dates = [
    Column("start").date().editable().validate_row(check_dates),
    Column("end").date().editable().validate_row(check_dates),
]
```

For a calculated field, list every key the function reads in
`dependencies`. The function can run when a row is loaded on a worker.
Avoid GUI calls there. A value such as `None` needs an explicit policy
before you use it in arithmetic.

## Find and replace

Use `stock.show_find_replace()` to open the dialog or call these methods
from your own controls.

```python
stock.find_next("bearing")
count = stock.replace_text("Bearing", "Bearing kit", column_key="part", case_sensitive=True)
assert count == 1
stock.undo()
```

Find Next starts after the current cell and wraps once. A single
replacement includes the current cell and replaces its first occurrence
if it matches. With `all_matches=True`, the method counts occurrences,
including multiple occurrences per cell. Matching is literal and ignores
case by default. Only editable, visible text and free-form badge cells in
matching rows participate. Lookup keys, restricted choices, formatted
numbers and filtered-out rows stay untouched. Each replacement call is
one undo step. To search all display types, use the ribbon search instead.

## Save or revert changes

Use `changes_changed` to enable a Save button whenever the number of
pending records becomes positive. Editing another field of an already
pending row leaves that count unchanged. Listen to `data_changed` for
individual values.

```python
save_button.setEnabled(stock.has_changes())
stock.changes_changed.connect(lambda count: save_button.setEnabled(count > 0))


def save():
    pending = stock.get_changes()
    try:
        with repository.transaction() as tx:
            for ident, record in pending["inserted"].items():
                tx.insert(ident, record)
            for ident, record in pending["updated"].items():
                tx.update(ident, record, pending["original"][ident])
            for ident, original in pending["deleted"].items():
                tx.delete(ident, original)
    except Exception as error:
        stock.set_status("error", message=str(error))
        return
    stock.accept_changes()
    stock.set_status()
```

Here `repository` and `save_button` belong to your application.
The [SQLite example](../examples/sqlite_invoices.py) implements the
transaction with real SQL, row versions and rollback. In a worker-based
save, prevent further editing or reconcile intervening edits before calling
`accept_changes()`. It accepts the **current** data. A failed save should
leave pending rows intact. Call `set_row_error(id, message)` to mark a
record for correction, or `revert_changes()` to restore the last baseline.

## Keyboard shortcuts

| Action name | Default | Scope |
| --- | --- | --- |
| `find` | Platform Find | Focus the ribbon search if present |
| `replace` | Platform Replace | Open the find and replace dialog |
| `copy_cells`, `clear_cells` | Ctrl+C, Delete | Cell selection mode |
| `copy_rows`, `menu` | Ctrl+Shift+C, Alt+Down | Requires the column menu |
| `paste`, `undo`, `redo` | Platform shortcuts | Table view with focus |

```python
stock.set_shortcut("replace", "Ctrl+H")
stock.set_shortcut("clear_cells", None)
```

Qt maps Ctrl to Command on macOS. Choose shortcuts that do not conflict
with your host window. Unavailable action names raise `KeyError`.
F2 and Return still start an editor. Escape cancels the active editor.
Space toggles an editable checkbox or invokes a cell action.

## Remember a view

```python
from PySide6.QtCore import QSettings

settings = QSettings("ExampleCo", "Inventory")
restored = stock.bind_settings(settings, "stock/main-v1")
if not restored:
    stock.sort_by("part")
```

Bind once per table, before showing the window. Choose a separate key for
each view and user. Changes to column layout, sorting, applied search and
filters are saved after a short delay and on close or hide. Call
`save_settings()` to flush immediately. Records, edits and selection are
excluded. Search and filter values are stored as readable JSON, so avoid
binding views that may contain sensitive queries. If you rename a filtered
field, use a new settings key or migrate the old JSON before loading it.
