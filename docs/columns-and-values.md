# Columns and values

A purchase line has a supplier, quantity and unit cost. The operator wants
supplier names, the database expects numeric IDs, and the amount needs to
change as soon as the quantity changes. Work through these blocks in order
with a `QApplication` running.

## Choose the row shape

| Input | Good fit | Contract |
| --- | --- | --- |
| Lists or tuples | A small, fixed grid | One cell for every configured column, including hidden columns, in definition order. |
| Dictionaries | Records from a service, file or query | Keys are field names. Missing cells display blank. Extra fields travel with the record. |
| A generator of either | Conversion in one pass | The table consumes it and keeps the records. For a bounded working set use [pages](data-sources-and-workers.md#page-a-large-query). |

Use mapping rows for `row_key`. Every ID must be present, unique, hashable and
equal to its copied value. Avoid mixing Python values that compare equal as
dictionary keys, such as `1` and `True`. A record's ID is immutable. Keep IDs
stable across refreshes even when a human-readable reference changes.

## Show labels and keep foreign keys

```python
from decimal import Decimal

from qtdatatable import CellStyle, Column, DataTable

suppliers = {7: "West Mill", 15: "Afon Parts"}


def line_total(row):
    units, price = row.get("units"), row.get("price")
    if units is None or price is None:
        return None
    return (units * price).quantize(Decimal("0.01"))


def over_budget(row):
    if row.get("total") is not None and row["total"] > row["limit"]:
        return CellStyle(bold=True)
    return None


lines = DataTable(
    row_key="line_id",
    columns=[
        Column("supplier").lookup(suppliers).editable().required().stretch(),
        Column("units").integer().editable().required().minimum(1),
        Column("price").currency().editable().required().minimum(0),
        Column("total")
        .currency()
        .computed(line_total, dependencies=["units", "price"])
        .style(over_budget),
    ],
    data=[
        dict(line_id="A", supplier=7, units=2, price=Decimal("3.25"), limit=10),
        dict(line_id="B", supplier=15, units=4, price=Decimal("2.50"), limit=20),
    ],
)
assert lines.get_cell("A", "supplier") == 7
assert lines.get_cell("A", "supplier", formatted=True) == "West Mill"
assert lines.get_cell("A", "total") == Decimal("6.50")
```

`limit` and `line_id` are metadata. They remain available through `get_row()`.
To offer a small set of string values, use `.choices(["Draft", "Sent"])`.
A mapping gives you a separate value and label. Labels must be unique,
nonempty strings. A missing choice can be blank unless a validation rule
requires it. Validate programmatic data at your application boundary.

| Operation on the supplier field | Value used |
| --- | --- |
| Editor, formatted copy, print, sort | The label, such as West Mill |
| `get_cell()`, exact filters, CSV, XLSX | The stored key, such as 7 |
| Search or contains | Raw text and displayed label |
| Paste and typed import | A recognised key or label, converted to the key |

```python
lines.sort_by("supplier")
assert lines.get_row_ids("visible") == ["B", "A"]
lines.set_filter("supplier", 7)
assert lines.get_row_ids("visible") == ["A"]
lines.clear_filters()
lines.search("afon")
assert lines.get_row_ids("visible") == ["B"]
lines.clear_search()
```

## Recalculate a dependent value

```python
lines.update_row("A", {"units": 4, "price": Decimal("3.00")})
assert lines.get_cell("A", "total") == Decimal("12.00")
assert lines.get_changes()["original"]["A"]["total"] == Decimal("6.50")
assert lines.pending_count() == 1
lines.undo()
assert lines.get_cell("A", "total") == Decimal("6.50")
```

List **every input** in `dependencies`. Initial loading computes all derived
fields. Later patches recalculate affected fields in dependency order.
A second computed column can depend on `total`. Cycles fail at setup.
Update the inputs and let the model calculate the output. Supplying a
patch for the computed key or using it as `row_key` raises `ValueError`.

Keep the function deterministic and free of widget access. A worker may
call it while preparing loaded rows. Handle missing values explicitly.
Include your rounding rule in the computation if the stored amount must
round. Setting the currency display to two places only changes the text.

## Choose a presentation

| Builder | Store | What to try |
| --- | --- | --- |
| `.progress()` | A fraction such as `0.75` | Use `percentage_input="points"` for a value of 75. The numeric label stays visible. |
| `.checkbox().editable()` | A boolean | Press Space to toggle a value. |
| `.duration()` | Whole seconds | `3661` displays as `01:01:01`. Edit the seconds. |
| `.multiline()` | Text with newlines | Increase row height to fit the desired number of lines. |
| `.tags()` | Comma-separated text | Supply a single string for each cell. |
| `.thumbnail()` | A local image path | Keep images small enough for responsive scrolling. |
| `.action("Open")`, `.icon("…")`, `.link()` | A caption, glyph or link text | Connect `action_triggered` and decide what your application opens. |

Use `.fmt(function)` for a custom string. It receives one nonempty value
and must return text. A formatter takes precedence over lookup formatting,
so keep it off a field whose configured labels you want to display.
For localisation and custom delegates, see [Customisation](customisation.md).
