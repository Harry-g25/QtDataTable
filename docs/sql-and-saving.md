# SQL and saving changes

This walkthrough saves a small work queue in SQLite. It uses a temporary
database and deliberately creates a conflict, so you can test recovery
without touching application data. Run the blocks in order with a
`QApplication`. The example writes synchronously to make the transaction
boundaries visible. Use a worker for a remote or slow database.

## Read records and keep a version

```python
import sqlite3
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory

from qtdatatable import Column, DataTable

folder = TemporaryDirectory()
database = Path(folder.name) / "queue.sqlite"


def connect():
    return sqlite3.connect(database)


with closing(connect()) as db, db:
    db.execute(
        "CREATE TABLE task (id INTEGER PRIMARY KEY, title TEXT NOT NULL, "
        "version INTEGER NOT NULL DEFAULT 1)"
    )
    db.executemany("INSERT INTO task(id, title) VALUES (?, ?)", [(1, "Pack"), (2, "Send")])

tasks = DataTable.from_query(
    connect,
    "SELECT id, title, version FROM task ORDER BY id",
    row_key="id",
    exclude=["version"],
    overrides={"title": Column("title").editable().required().stretch()},
    show_changes=True,
)
assert tasks.get_row(1)["version"] == 1
assert tasks.get_column_keys() == ["id", "title"]
```

`from_query` waits for the worker to read the result and infer its columns.
Use it for a small result at startup. For non-blocking delivery define
the columns first and call [load_sql](data-sources-and-workers.md#load-without-freezing-the-window).
The version is metadata. It is available to the save routine even though
it has no visible column. Give joined fields distinct aliases in the query.

## Inspect pending work

```python
tasks.set_cell(1, "title", "Pack and label")
tasks.delete_row(2)
tasks.add_row({"id": 3, "title": "Collect", "version": 1})
work = tasks.get_changes()
assert work["fields"][1] == ("title",)
assert work["original"][1]["title"] == "Pack"
assert set(work["deleted"]) == {2}
assert set(work["inserted"]) == {3}
assert tasks.pending_count() == 3
```

The table keeps accepted records separately from the current values.
`updated` holds full new records. `original` holds their accepted versions.
`deleted` contains the accepted copies of removed records. An insertion
followed by deletion before a save leaves no pending insertion. The
returned dictionaries are independent. Prepare bound parameters from the
writable fields your application recognises.

## Commit the batch

```python
class ConcurrentChange(Exception):
    pass


def save_tasks():
    changes = tasks.get_changes()
    versions = {}
    with closing(connect()) as db, db:
        for ident, old in changes["deleted"].items():
            result = db.execute(
                "DELETE FROM task WHERE id = ? AND version = ?", (ident, old["version"])
            )
            if result.rowcount != 1:
                raise ConcurrentChange(ident)
        for ident, row in changes["updated"].items():
            expected = changes["original"][ident]["version"]
            result = db.execute(
                "UPDATE task SET title = ?, version = version + 1 WHERE id = ? AND version = ?",
                (row["title"], ident, expected),
            )
            if result.rowcount != 1:
                raise ConcurrentChange(ident)
            versions[ident] = {"version": expected + 1}
        for ident, row in changes["inserted"].items():
            db.execute("INSERT INTO task(id, title) VALUES (?, ?)", (ident, row["title"]))
            versions[ident] = {"version": 1}
    tasks.update_rows(versions)
    tasks.accept_changes()
    tasks.set_status()


save_tasks()
assert not tasks.has_changes()
assert tasks.get_row(1)["version"] == 2
```

The connection context commits on a clean exit and rolls back a raised
exception. `closing` then releases the connection. The GUI adopts the
new versions only after the commit. This schema gives the application
control of integer IDs. If the database generates IDs or computes fields,
retrieve the committed records and reconcile their identities explicitly.

## Reproduce a conflict and recover

```python
tasks.set_cell(1, "title", "Pack today")
tasks.delete_row(3)
with closing(connect()) as db, db:
    db.execute("UPDATE task SET title = ?, version = version + 1 WHERE id = ?", ("Packed", 1))

try:
    save_tasks()
except ConcurrentChange as error:
    ident = error.args[0]
    tasks.set_status("error", message=f"Task {ident} changed elsewhere")

assert tasks.pending_count() == 2
with closing(connect()) as db:
    assert db.execute("SELECT title FROM task WHERE id = 3").fetchone() == ("Collect",)
    current = [
        dict(zip(("id", "title", "version"), row, strict=True))
        for row in db.execute("SELECT id, title, version FROM task ORDER BY id")
    ]

proposal = tasks.get_changes()["updated"][1]["title"]
assert proposal == "Pack today" and current[0]["title"] == "Packed"
```

The deletion ran first. The version check then failed on the update, so
SQLite rolled back both operations. The database still has task 3 and the
operator can inspect both local changes. For a row that still exists in
the widget, `set_row_error(id, message)` can mark the affected record.

Here the operator chooses to discard both local changes and use the
database values. In an application, present the differences first.

```python
tasks.revert_changes()
tasks.sync_rows(current, remove_missing=True)
tasks.set_status()
assert tasks.get_cell(1, "title") == "Packed"
assert tasks.get_row_ids() == [1, 3]
folder.cleanup()
```

For a background save, capture `get_changes()` on the GUI thread. Open the
connection and execute SQL in the worker. Deliver results through a queued
signal. Disable further edits until delivery or reconcile newer changes
before accepting. `accept_changes()` covers the whole current table.

The [invoice application](../examples/sqlite_invoices.py) adds a customer
lookup, decimal conversion, buttons and export. For a large query read
[the provider contract](data-sources-and-workers.md#implement-a-provider).
