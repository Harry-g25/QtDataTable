# Customisation

## Column configuration

Start with `Column("customer").title("Customer").primary().stretch()`.
Strings, mappings, `ColumnConfig` and `TableColumn` are also supported.
The [column guide](api-reference.md#editing-and-presentation) covers lookup
labels, validators, computed fields and conditional styling.

| Field | Default and behaviour |
| --- | --- |
| `key` | Required distinct non-blank string used to read cells and call table methods. |
| `title` | Defaults to the key. Used for the header and export. |
| `type` | Defaults to `"text"`. Controls formatting and the editor. |
| `width` | Optional fixed width in Qt logical pixels. Without a fixed width or stretch, the user can drag the header edge. |
| `min_width` | Defaults to 48 logical pixels. Applies to stretched and manually resized columns. |
| `stretch` | Defaults to `False`. Shares spare space with other stretched columns. Incompatible with a fixed `width` on the same column. |
| `alignment` | Defaults to right for numbers and left for other values. Choose `"left"`, `"center"`, or `"right"`. |
| `sortable`, `filterable`, `searchable`, `visible` | Each defaults to `True`. |
| `editable` | Defaults to `None`, which inherits the table setting. `True` and `False` override it. |
| `format` | Optional display format. See the table below. |
| `currency_symbol` | Defaults to `"£"`. Used for the currency display. |
| `percentage_input` | Defaults to `"fraction"`. Choose `"points"` for whole percentage points. |
| `badges` | Optional mapping keyed by status text. Values may be `BadgeStyle` instances or dictionaries. |
| `validator` | Optional callable for parsed edits. Return `None` to accept or a message to reject. Programmatic row input retains its permissive scalar rules. |
| `formatter` | Optional callable returning display text for nonempty raw values. Choose either `format` or `formatter`. The result also feeds tooltips, search and formatted row copy. |
| `choices` | Mapping of raw keys to unique display labels. Use `.lookup()` for foreign keys. |
| `compute`, `dependencies` | A pure function of the row and the keys whose changes require recalculation. |
| `checks`, `row_validator` | Additional field checks and an optional function of the parsed value and candidate record. |
| `presentation`, `action_label` | A presentation such as `"progress"`, `"checkbox"` or `"button"` and an optional caption. |
| `style`, `primary` | Conditional cell style and additional emphasis. |
| `locale_name` | Override the table locale for this column. Explicit format strings take precedence. |

## Column sizing

Set `stretch_columns=True` on the table to stretch every column without a
fixed width. Leave it off to choose individual columns with
`Column("customer").min_width(180).stretch()` or `{"key": "customer", "stretch": True}`.
For example, in a 700-pixel viewport, a 90-pixel fixed column leaves 610
pixels. Two stretched columns with minimums of 180 and 110 get 160 extra
pixels each, ending at 340 and 270. Hidden columns take no space. If the
minimums exceed the available width, the view scrolls horizontally.

Right-click a header or press Alt+Down to toggle **Stretch column**. Turning
stretch off leaves the current width and lets the user drag the edge.
**Reset column layout** restores the original order, sizing and visibility.
Use `get_column_layout()` and `restore_column_layout()` to preserve user changes
across sessions.

## Display formats and editors

| Type | Native input and default display | Editing and custom display |
| --- | --- | --- |
| `text` | Text, or the string form of another scalar | Free-text editor. The optional format is a Python string format specifier such as `.12`. |
| `integer` | Whole numbers with grouping, for example `1,234` | Whole-number input. Use a format such as `08.0f`. |
| `number` | Numbers with grouping and two decimals | Decimal input. Use a format such as `,.3f`. |
| `currency` | Major currency units, for example `Decimal("12.34")` displays as `£12.34` | Decimal input in major units. Set `currency_symbol` and an optional format such as `,.2f`. |
| `percentage` | `0.25` displays as `25%` in fraction mode. In points mode, `25` displays as `25%`. | Enter the stored scale without a percent sign. Use a format such as `.1%` for one decimal place. |
| `date` | `date`, displayed as `YYYY-MM-DD` | ISO date entry. Set a `strftime` format, for example `%d %b %Y`. |
| `datetime` | `datetime`, displayed as `YYYY-MM-DD HH:MM` | ISO date-time entry, including optional UTC offset. Set a `strftime` format for display. |
| `boolean` | `True` displays as Yes; `False` displays as No | Dropdown for Yes, No and Blank. |
| `badge` | Status text with a rounded background | Free-text editor and per-status display labels and colours. |

An empty numeric, date or date-time edit stores `None`. Invalid edits keep the
entered text in the editor, preserve the stored value and emit `edit_rejected`.
The validation message is shown below the table and attached to the editor's
accessible description. Press Escape to cancel an edit. The row-key column is
read-only. Programmatic updates use the same
scalar types as input data and can preserve mixed values. Display formatting
does not change the stored value. A mixed value such as `"TBD"` in a currency
column displays as text.

Keep a custom formatter deterministic for a given stored value and handle
the raw types your application supplies. A formatter is called on the GUI
thread and its result may be cached for search. For a specialised renderer or
editor, pass a factory such as `lambda view: MyDelegate(view)` to
`table.set_column_delegate("status", factory)`. Create a separate delegate
instance for each column. Preserve visible and accessible cell text,
selection and focus feedback, and submit edits via the Qt model's edit role.

## Status badges

Built-in statuses include Completed, In Progress, Pending, Failed and
Cancelled. Unknown statuses use a neutral badge. Keys are matched
case-insensitively, and built-in badges have theme-specific text and fill colours.
Custom backgrounds use black or white for contrast unless you set a foreground.

```python
status = ColumnConfig(
    "status",
    title="Status",
    type="badge",
    badges={
        "waiting_qa": BadgeStyle(
            label="Awaiting QA",
            background="#dce9ff",
            dark_background="#365484",
        ),
    },
)
```

`BadgeStyle` accepts optional `label`, `background`, `dark_background`, `foreground` and `dark_foreground` values.
If the dark colour is omitted, a supplied background applies to both themes.

## Conditional styling and actions

```python
from qtdatatable import CellStyle, Column, DataTable


def overdue(row):
    if row.get("days_late", 0) > 0:
        return CellStyle(foreground="#91271b", background="#fff0e9", bold=True)
    return None


jobs = DataTable(
    columns=[
        Column("customer").primary().stretch(),
        Column("days_late").integer().style(overdue),
        Column("progress").progress(),
        Column("approved").checkbox().editable(),
        Column("open").action("Open").no_filter().no_sort(),
    ],
    row_key="id",
    theme="light",
)
jobs.action_triggered.connect(lambda ident, key: print(key, jobs.get_row(ident)))
```

Use `row_style=overdue` to apply the same rule across columns. A cell
rule takes precedence if it returns a style. Selection and hover override
conditional colours. Pick colours with enough contrast in both themes if
your app switches palettes. Rules run while painting, so avoid I/O or
expensive lookups. Actions emit the record ID and key. The host chooses
which form or link to open.

## Themes

`ThemeConfig(mode="auto")` follows the platform colour scheme when available.
It falls back to the application's palette when Qt reports an unknown scheme.
Use `mode="light"` or `"dark"` for a fixed base, or `"system"` to use the
application palette.

```python
table.set_theme(
    ThemeConfig(
        mode="dark",
        background="#142131",
        header_background="#1f3147",
        selected="#2e5473",
        hovered="#273b50",
        font_family="Segoe UI",
        font_size=11,
        row_height=44,
    )
)
```

Set `separators=False` for uninterrupted row backgrounds and
`status_text` to adjust the footer colour. For a working dark and light
comparison, run `python examples/theme_showcase.py`.

The optional colour fields are `background`, `text`, `header_background`,
`header_text`, `border`, `selected`, `selected_text`, `hovered`, and
`alternate`. Override `focus`, `inactive_selected`, `disabled_text`, or
`error_text` to tune those states. Use opaque Qt colour names or hex colours.
The font size is in points. Geometry is in logical pixels. `cell_padding`
controls horizontal cell padding, `header_padding` controls vertical header
padding, and `control_height` sets the minimum content height for input controls.
The `"compact"`, `"normal"` and `"comfortable"` density presets start at
28, 36 and 44 pixels and grow to fit the font. An explicit theme row height
takes precedence over the constructor row height and density.

[API reference](api-reference.md) · [Theme example](../examples/theme_showcase.py)
