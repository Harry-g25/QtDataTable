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

During a scattered sorted deletion the ordering proxy groups removed
records once at the tail, tracks surviving IDs across incremental source
signals and rebuilds the final position map once. Accepted records and
undo entries share immutable record versions. A set of changed IDs lets
the footer and pager read the pending count without scanning the table. Updates replace records
instead of mutating accepted data.

The delegate paints only visible cells. A temporary editor exists while a user
edits a cell. The view uses a fixed row height and calculates stretched widths
from the viewport. Rendering, formatting and model state stay separate.

Record lookup by ID uses a dictionary. Sorts, filters and snapshot creation
run synchronously on the GUI thread by default. `search_async()` matches immutable text batches in a worker. A GUI timer
feeds a bounded queue and each batch is checked against the data revision.
The worker publishes a set of matching IDs only when the full search is complete. See the benchmark for measured limits.
`load_async()` fetches and consumes rows on a background worker. SQL queries
and `JsonApiSource` supply row iterators to that same pipeline. A queued Qt
signal delivers validated records. The GUI thread verifies the active request
and data revision before applying an atomic replacement or incremental batch.
A semaphore bounds queued batches. `PageController` uses the same loading path
and maintains a separate bounded cache of query results. The GUI thread owns the widget and
model. An owned export snapshot can leave that thread for file writing.

## Ownership of optional tools

The widget owns the ribbon, edit dialog, preferences timer, grouping panel
and frozen view. Cell operations map displayed coordinates to IDs before
the model validates a batch. File readers assemble a prepared append and
report validation errors before the first insert notification. Group
details use source IDs and are created in batches on expansion.

A page controller owns the optional pager and cache. The controller
publishes a request only when its rows have loaded successfully.
Matching exports use that committed request and validate provider counts
before the temporary CSV can replace its destination.

## Development checks

```powershell
python -m pip install -e ".[dev,docs,excel,benchmark,frames]" sqlalchemy
python -m pytest --cov=qtdatatable --cov-report=term-missing
python scripts/build_docs.py --check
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
Qt backend. CI checks Windows, Linux and macOS, with native keyboard and header smoke tests on Windows and macOS. Each job also runs against the installed wheel. The release workflow reuses these
checks before [publishing to PyPI](publishing.md). Run the benchmark workflow
manually to collect a report.
Use the [manual GUI checklist](getting-started.md#manual-gui-checks) for
platform-specific interaction and rendering.
