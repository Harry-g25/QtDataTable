# Working with records

Suppose an operator is chasing overdue jobs. They need to sort by balance,
work on a subset, and open a detail form for the correct customer even after
the order changes. This walkthrough uses the same table throughout. Run each
block in order with a `QApplication` already running.

## Stable row IDs

```python
from datetime import date
from decimal import Decimal

from qtdatatable import Column, DataTable, Filter, FilterGroup

table = DataTable(
    columns=[
        Column("customer").title("Customer").primary().stretch(),
        Column("status").title("Status").badge().editable().choices(["Due", "Paid"]),
        Column("balance").title("Balance").currency().editable().minimum(0),
        Column("due").title("Due date").date(),
    ],
    data=[
        dict(id=17, customer="Afon", status="Due", balance=Decimal("80"), due=date(2026, 5, 6)),
        dict(id=42, customer="Lane", status="Due", balance=Decimal("125"), due=date(2026, 5, 5)),
        dict(id=93, customer="Afon", status="Paid", balance=Decimal("0"), due=None),
    ],
    row_key="id",
    selection_mode="multiple",
    show_row_count=True,
    show_changes=True,
)
table.sort_by("balance", ascending=False)
assert table.get_row_ids() == [17, 42, 93]
assert table.get_row_ids("visible") == [42, 17, 93]
```

The ID lives in each dictionary even though it has no visible column.
Use `table.get_row(42)` to fill the detail form. The result is a copy.
Submit changes through `update_row()`. Editing the returned dictionary only
changes your copy. Without a `row_key`, the table allocates increasing IDs
that are useful within the same widget, but unsuitable for matching a new
snapshot to an old one.

## Search and filter

Search looks for a case-insensitive substring across the configured search
fields. Filters let you describe a precise result. Here the table shows due
jobs where either the balance reaches £100 or the customer is Afon.

```python
table.set_filters(
    [
        Filter("status", "exact", "Due"),
        FilterGroup(
            "or",
            [
                Filter("balance", "range", Decimal("100")),
                Filter("customer", "contains", "afon"),
            ],
        ),
    ]
)
table.set_sort([("due", True), ("balance", False)])
table.show_total("balance", scope="matching")
assert table.aggregate("balance") == Decimal("205")
table.search("£125.00")
assert table.get_row_ids("visible") == [42]
table.clear_search()
```

A range includes both bounds. Use `Filter("due", "null", True)` to find
missing dates. `Filter("due", "last_days", 7)` includes today and six
preceding calendar days, calculated when the predicate is applied. Reapply
it after midnight in a long-running application. Top-level expressions
combine with AND. Removing a group chip removes its whole expression.

Right-click a header and open **Filter values**. For up to 30 distinct
values the menu offers individual check marks. A longer list has a search
box and an **Apply** button. Narrow the list, tick values and search again
to add more. Applying no ticks removes that field's filter. For a status
column with a fixed vocabulary, define `.choices()` so users can pick a
status before any record uses it.

## Edit a cell

```python
table.select_rows([17, 42])
assert table.aggregate("balance", scope="selected") == Decimal("205")
table.update_selected_rows({"status": "Paid"})
assert table.row_count(visible=True) == 0
assert table.pending_count() == 2
table.undo()
assert table.row_count(visible=True) == 2
```

The selected IDs are captured before the first edit. Both records change
even though the filter hides each newly paid job. Undo restores the values.
Selection of filtered-out rows is cleared. Use `data_edited` for user
edits and `data_changed` for both user and application updates. These
signals are emitted after the batch commits. Schedule a subsequent
mutation using `QTimer.singleShot(0, callback)`.

## Add actions and summaries

```python
table.clear_search_and_filters()
table.group_by("customer", subtotal="balance")
table.freeze_columns(1)
table.add_row_action("Open jobs", lambda ids: print([table.get_row(i) for i in ids]))
table.add_toolbar_action(
    "Select due",
    lambda ids: table.select_rows(table.find_row_ids("status", "Due", scope="visible")),
)
```

Activate a group detail to select the record in the table. Counts and
subtotals cover all matching rows. Opening a group builds at most 200
details at once. Activate **Show more…** for the next batch. Collapsed
groups still contribute to the footer. Use `group_by(None)` and
`freeze_columns(0)` to return to the standard view.

## Export rows

```python
table.set_filter("status", "Due")
table.export_csv("due-jobs.csv", scope="visible")
```

The file contains the two due jobs in the current sort order. The
undisplayed ID is metadata and has no export column. If another program
needs the ID, configure a hidden `Column("id").hide()` and pass
`include_hidden=True`. See [file formats and export scopes](files-and-export.md)
for how column order, formatting and selection affect the result.
