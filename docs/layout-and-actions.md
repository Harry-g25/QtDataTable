# Layout and actions

This dispatch table shares the screen with a detail form. The operator
needs a short ribbon, a fixed reference at the left and an action that
works on several jobs. Run the blocks together after creating the Qt
application. Call `board.show()` to try the controls.

## Pick the available controls

```python
from qtdatatable import DEFAULT_RIBBON, Column, DataTable, ThemeConfig

board = DataTable(
    columns=[
        Column("job").title("Job").width(94),
        Column("site").title("Site").primary().stretch().min_width(160),
        Column("state").title("State").badge().choices(["New", "Ready"]),
        Column("open").title("Details").action("Open").width(96).no_sort().no_filter(),
    ],
    row_key="job",
    data=[
        {"job": "J8", "site": "Dock", "state": "New"},
        {"job": "J9", "site": "Stores", "state": "Ready"},
    ],
    ribbon=["search", "columns"],
    selection_mode="multiple",
    accessible_name="Jobs awaiting dispatch",
    movable_columns=True,
    show_row_count=True,
    show_changes=True,
    theme=ThemeConfig(mode="system", density="compact"),
)
board.resize(760, 360)
board.set_filter("state", "New")
board.set_ribbon([])
assert board.get_row_ids("visible") == ["J8"]
board.set_ribbon(DEFAULT_RIBBON)
assert board.ribbon == ("search", "filters", "columns")
board.clear_filters()
```

Omitting `ribbon` uses the defaults for search and filters and includes
Columns. An explicit sequence controls order and membership. Give each
control once. An empty sequence is useful when a host window supplies
its own search bar. A separate toolbar can still hold application actions.

- `remove_ribbon_item("search")` hides the input and disables its Find
  shortcut. Existing text stays applied. Use `clear_search()` to remove it.
- `add_ribbon_item("search")` appends the search box if absent. Call
  `set_ribbon(DEFAULT_RIBBON)` to restore the original order.
- `column_menu=False` turns off the header context menu, Alt+Down and
  the row-copy shortcut. The ribbon's column picker is independent.
- Set `.no_filter()`, `.no_sort()` or `.no_search()` on an individual
  column when that operation does not make sense for its contents.

## Handle clicks and selections

```python
def show_record(ident, key):
    if key == "open":
        print(board.get_row(ident)["site"])


def mark_ready(ids):
    if ids:
        board.update_rows({ident: {"state": "Ready"} for ident in ids})


board.action_triggered.connect(show_record)
board.add_toolbar_action("Mark ready", mark_ready)
board.add_row_action("Mark ready", mark_ready)
board.select_rows(["J9", "J8"])
assert board.get_selected_ids() == ["J8", "J9"]
mark_ready(board.get_selected_ids())
assert board.pending_count() == 1
board.undo()
```

The button and the context action receive a list of selected IDs in
display order. Right-clicking an unselected record first targets that
record. A toolbar action may receive an empty list. The **Open** cell
has its own signal carrying just the activated ID and column key.

| Need | Connect | Handler arguments |
| --- | --- | --- |
| Open the clicked record | `row_double_clicked` | ID and independent record |
| Identify a field | `cell_clicked` or `cell_double_clicked` | ID and stable column key |
| Enable a selection action | `selection_ids_changed` | List of IDs |
| Populate several detail panels | `selection_changed` | IDs and copied records |
| Update a detail value | `data_changed` | ID, key, old value, new value |
| Distinguish editor activity | `data_edited` | Same four arguments for user edits |
| Enable Save or Revert | `changes_changed` | Count of distinct pending IDs |

The selection signals track membership. Sorting the same selected IDs
does not by itself trigger them. Read the selection at the time an
order-sensitive action runs. Prefer the IDs-only signal for a large
selection to avoid copying every row. To change records in response to
a model notification, schedule the next update with `QTimer.singleShot(0, callback)`.

## Adapt to available width

```python
layout = board.get_column_layout()
board.auto_fit(sample_size=100, maximum=300)
board.set_column_stretch("site")
board.freeze_columns(1)
board.hide_column("state")
assert board.get_column_keys(visible=True) == ["job", "site", "open"]
board.restore_column_layout(layout)
board.freeze_columns(0)
assert board.is_column_visible("state")
```

Auto-fit measures headings and the first matching rows up to the sample
size. It sets fixed widths. Reapply stretch to fields that should absorb
extra space. A column minimum takes priority over the requested cap.
Freezing follows the leading **visible** columns. Reordering or hiding
a column can therefore change which field stays pinned.

A saved column layout has `version` and a `columns` list in visual order.
Each entry contains `key`, `width`, `visible` and `sizing`. The sizing modes
are `fixed`, `interactive` and `stretch`. Restoring ignores removed columns
and appends new ones. Keep the original keys when translating titles.
`reset_column_layout()` restores construction defaults. Store a
[full view](filters-and-sorting.md#store-a-named-view) to include filters
and sorting as well. Restore the ribbon, theme and frozen count separately.

## Support keyboard and screen reader users

Give each table a specific `accessible_name`. Include text in a status badge
and an understandable label for an action. Test the table with the keyboard
before adding shortcuts. Verify that Tab reaches the controls, that Return
or Space activates a focused action and that a failed edit leaves readable
feedback. Keep important context outside colour and hover effects.

For a small window, try hiding the filter editor while keeping the active
conditions. Always offer a way to clear them. For large fonts, let density
determine row height before adding a fixed override. See the
[key bindings](editing-workflows.md#keyboard-shortcuts) and
[manual GUI checks](getting-started.md#manual-gui-checks).
