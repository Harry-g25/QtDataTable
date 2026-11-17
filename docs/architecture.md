# Architecture

```text
Application
    |
DataTable (QWidget)
    |
TableView (QTableView) --- DataTableDelegate --- ThemeManager
    |
DataTableProxyModel (QSortFilterProxyModel)
    |
RowOrderModel (QAbstractProxyModel)
    |
DataTableModel (QAbstractTableModel) --- ColumnConfig and formatters
```

`DataTable` owns the layout, controls, model, proxy and view. The source model
owns row data in insertion order and maps stable IDs to source positions.
The ordering proxy maps sorted positions to source positions using a stable
permutation. Qt's filter proxy preserves that order and applies search and
column filters. The widget maps selected and clicked indexes through both
layers before reading records. Clearing a filter can reuse the existing order.

The source model validates batches before insertion or replacement. Batch
insertion and deletion use Qt row signals. Bulk deletions update lookup
positions once after removing contiguous source ranges. Bulk edits commit
validated data before emitting precise Qt cell notifications and public field
events. `set_data()` and `clear()` reset the source model. The ordering proxy
caches active sort keys and preserves persistent indexes across relayouts.
Repeated searches can reuse a bounded cache of case-folded raw and formatted
text. It is invalidated on relevant edits, removals and replacements.

The delegate paints only visible cells. A temporary editor exists while a user
edits a cell. The view uses a fixed row height and calculates stretched widths
from the viewport. Rendering, formatting and model state stay separate.

Record lookup by ID uses a dictionary. Sorts, filters and snapshot creation
run synchronously on the GUI thread. See the benchmark for measured limits.
`load_async()` fetches and consumes rows on a background worker. A queued Qt
signal delivers results, and the GUI thread checks that the request is current
before applying it through `set_data()`. The GUI thread owns the widget and
model. An owned export snapshot can leave that thread for file writing.

## Development checks

```powershell
python -m pip install -e ".[dev,excel,benchmark]"
python -m pytest
python -m ruff check .
python -m ruff format --check .
python -m mypy
python -m mypy examples
python -m build
python -m twine check --strict "dist/*"
```

The tests default to Qt's offscreen platform. They use
`QAbstractItemModelTester` on the source, ordering and filter models and treat
model warnings as failures. Set `QT_QPA_PLATFORM` to run against a different
Qt backend. The Windows CI matrix checks minimum and current Qt environments,
the native header and the installed wheel. The release workflow reuses these
checks before [publishing to PyPI](publishing.md). Run the benchmark workflow
manually to collect a report.
Use the [manual GUI checklist](getting-started.md#manual-gui-checks) for
platform-specific interaction and rendering.
