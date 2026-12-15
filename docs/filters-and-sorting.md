# Filters and sorting

Build a dispatch queue that includes urgent jobs and jobs that have no
appointment. Search can narrow this queue further without discarding the
rules. The snippets share one table and require a running `QApplication`.

## Define the search area

```python
from datetime import date
from decimal import Decimal

from qtdatatable import Column, DataTable, Filter, FilterGroup

queue = DataTable(
    columns=[
        Column("site").primary(),
        Column("status").badge().choices(["Open", "Closed"]),
        Column("fee").currency(),
        Column("visit").date(),
        Column("reference").hide().no_search(),
    ],
    row_key="id",
    search_columns=["site", "fee"],
    data=[
        dict(id=11, site="North", status="Open", fee=Decimal("10"), visit=None),
        dict(id=12, site="West", status="Open", fee=Decimal("80"), visit=date(2026, 5, 8)),
        dict(id=13, site="North", status="Closed", fee=Decimal("90"), visit=None),
        dict(id=14, site="East", status="Open", fee=Decimal("10"), visit=date(2026, 5, 9)),
    ],
)
queue.search("£80.00")
assert queue.get_row_ids("visible") == [12]
queue.clear_search()
```

Search matches substrings without requiring a particular case. It checks
raw text and display text such as currency symbols and lookup labels.
Column visibility controls presentation. Use `.no_search()` to exclude a
field or pass a list of allowed keys to `search_columns`. A value in
metadata has no searchable column. Hiding a field still leaves it available
to the application and to exports that include hidden fields.

## Combine AND and OR

```python
urgent = FilterGroup(
    "or",
    [Filter("fee", "range", Decimal("50")), Filter("visit", "null", True)],
)
queue.set_filters([Filter("status", "exact", "Open"), urgent])
assert queue.get_row_ids("visible") == [11, 12]
queue.search("north")
assert queue.get_row_ids("visible") == [11]
queue.clear_search()
assert queue.find_row_ids("site", "west", mode="contains", scope="visible") == [12]
assert queue.row_count(visible=True) == 2
```

`set_filters` replaces the complete list and validates it before changing
the result. Top-level conditions are joined by AND. A group must have at
least one child and can contain further groups. Use `find_row_ids` to ask
a question about the current result without editing its filters.

| Operator | Example | Local meaning |
| --- | --- | --- |
| `exact` | `Filter("status", "exact", "Open")` | Raw equality, case-sensitive for strings. Boolean and numeric values are distinct. |
| `contains` | `Filter("site", "contains", "nor")` | Substring of raw or formatted text. Missing cells do not match. |
| `in` | `Filter("site", "in", ["East", "West"])` | Match any member by exact equality. An empty collection matches nothing. |
| `range` | `Filter("fee", "range", 10, 80)` | Inclusive bounds from one numeric or temporal group. Supply `None` for an open end. |
| `null` | `Filter("visit", "null", False)` | Keep present values. An empty string is present. Use `True` for missing values. |
| `last_days` | `Filter("visit", "last_days", 7)` | Today and the six prior calendar days. Apply again after the date changes. |

For a single field, `set_filter(key, value)` replaces its top-level
condition. `set_filter(key, None)` removes it. Neither rewrites a nested
group. Use `set_null_filter(key)` to find missing values. Calling
`clear_filters()` keeps search active. Use `clear_search_and_filters()`
to clear both, leaving the sort in place.

A date used as the upper bound on datetimes represents midnight. For an
entire final day use an explicit end-of-day datetime. Keep a consistent
timezone convention when comparing timestamps.

## Make the order predictable

```python
queue.set_sort([("fee", False), ("site", True)])
assert queue.get_row_ids("visible") == [12, 11]
queue.clear_filters()
assert queue.get_row_ids("visible") == [13, 12, 14, 11]
assert queue.get_row_ids() == [11, 12, 13, 14]
```

The first key has highest priority. `True` means ascending. Equal fees
put East ahead of North. Remaining ties keep source order. Missing
values, empty strings and numeric NaN sort last. Text uses case-folded
ordering and choices sort by label. Convert numeric strings on input
to avoid lexical order. A header click or `sort_by()` chooses one sort
key. `clear_sort()` returns to source order without clearing filters.

## Store a named view

```python
import json

queue.set_filters([urgent])
saved = json.dumps(queue.get_view_state())
queue.clear_sort()
queue.clear_filters()
queue.restore_view_state(json.loads(saved))
assert queue.get_row_ids("visible") == [13, 12, 11]
```

A saved view captures layout, applied search, conditions and sort keys.
Keep the JSON under a key that identifies the screen and schema. Remove
or translate obsolete predicates before restoring a renamed column.
For automatic storage see [Remember a view](editing-workflows.md#remember-a-view).

On a paged widget these calls operate on the currently loaded page.
Send a [PageRequest](data-sources-and-workers.md#page-a-large-query) to
apply conditions globally. A provider can have different collation and
null semantics. Test the same examples against your backend.
