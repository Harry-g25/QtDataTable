"""Worker-side fetching and internal state for DataTable.load_async."""

from collections.abc import Callable, Generator, Iterable, Mapping
from dataclasses import dataclass, field
from itertools import islice
from threading import Event, Semaphore
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from .table import DataTable

from PySide6.QtCore import QObject, Signal

from .model import PreparedRows, RowData, RowInput, RowSchema

FetchRows = Callable[[], Iterable[RowInput]]
LoadSuccess = Callable[[list[RowData]], None]
LoadError = Callable[[Exception], None]
ConflictPolicy = Literal["keep", "report", "replace"]
LoadResult = PreparedRows | Exception | None


class LoadConflictError(RuntimeError):
    """The local data changed during an asynchronous request."""


@dataclass(slots=True)
class Batch:
    rows: PreparedRows
    slots: Semaphore


class LoadSignals(QObject):
    completed = Signal(object, object)
    batch = Signal(object, object)
    searched = Signal(object, object)

    def __init__(self) -> None:
        super().__init__()
        # The relay only emits. With no affinity it cannot receive events, and
        # it can outlive the table until a blocked worker releases it.
        self.moveToThread(None)  # type: ignore[arg-type]  # PySide6 accepts None at runtime.


@dataclass(slots=True)
class LoadRequest:
    on_success: LoadSuccess | None
    on_error: LoadError | None
    clear_on_error: bool
    data_revision: int
    conflict_policy: ConflictPolicy
    on_complete: Callable[[int], None] | None
    on_progress: Callable[[int], None] | None
    count: int = 0
    cancelled: Event = field(default_factory=Event)


@dataclass(slots=True, weakref_slot=True)
class LoadState:
    request: LoadRequest | None = None
    revision: int = 0
    search: Event = field(default_factory=Event)

    def close(self) -> None:
        self.search.set()
        self.invalidate()

    def invalidate(self) -> bool:
        self.revision += 1
        request, self.request = self.request, None
        if request is None:
            return False
        request.cancelled.set()
        return True


def run_load(
    fetch_rows: FetchRows,
    cancelled: Event,
    signals: LoadSignals,
    schema: RowSchema,
    next_id: int,
    batch_size: int | None,
    buffer_size: int,
) -> None:
    """Prepare owned records away from Qt, bounding outstanding incremental batches."""
    if cancelled.is_set():
        return
    result: LoadResult = None
    try:
        fetched = fetch_rows()
        if isinstance(fetched, (str, bytes, Mapping)):
            raise TypeError("data must be an iterable of rows")
        iterator = iter(fetched)

        def rows() -> Generator[RowInput, None, None]:
            while not cancelled.is_set():
                try:
                    row = next(iterator)
                except StopIteration:
                    return
                if not cancelled.is_set():
                    yield row

        try:
            stream = rows()
            if batch_size is None:
                result = schema.prepare(stream, next_id)
            else:
                slots = Semaphore(buffer_size)
                while not cancelled.is_set():
                    if not slots.acquire(timeout=0.05):
                        continue
                    prepared = schema.prepare(islice(stream, batch_size), next_id)
                    if not prepared.records or cancelled.is_set():
                        break
                    next_id = prepared.next_id
                    signals.batch.emit(cancelled, Batch(prepared, slots))
        finally:
            if isinstance(iterator, Generator):
                iterator.close()
    except Exception as error:
        result = error
    if not cancelled.is_set():
        signals.completed.emit(cancelled, result)


def active_load(table: "DataTable", cancelled: Event) -> LoadRequest | None:
    request = table._loads.request
    if request is None or request.cancelled is not cancelled:
        return None
    if table._model.revision != request.data_revision and request.conflict_policy != "replace":
        table.cancel_load()
        if request.conflict_policy == "report":
            error = LoadConflictError("Local changes made during loading were kept")
            table.set_status("error", message=str(error))
            table.load_conflict.emit(error)
            if request.on_error:
                request.on_error(error)
        return None
    return request


def receive_batch(table: "DataTable", cancelled: Event, batch: Batch) -> None:
    try:
        request = active_load(table, cancelled)
        if request is None:
            return
        try:
            revision = table._model.revision
            if request.count:
                table._model.append_loaded(batch.rows)
            else:
                table._model.replace_rows(batch.rows)
            request.data_revision = revision + 1
            request.count += len(batch.rows.records)
        except Exception as error:
            table._finish_load(cancelled, error)
            return
        if active_load(table, cancelled):
            table.load_progress.emit(request.count)
            if request.on_progress and table._loads.request is request:
                request.on_progress(request.count)
    finally:
        batch.slots.release()


def finish_load(table: "DataTable", cancelled: Event, result: LoadResult) -> None:
    request = active_load(table, cancelled)
    if request is None:
        return
    revision = table._loads.revision + 1
    error: Exception | None = None
    if isinstance(result, Exception):
        table.cancel_load()
        error = result
    elif result is None and request.count:
        table.cancel_load()
    else:
        try:
            table.set_data(result if result is not None else ())
        except Exception as invalid_rows:
            error = invalid_rows
    if table._loads.revision != revision:
        return
    if error is None:
        count = table.row_count()
        snapshot = table.get_data() if request.on_success else None
        if request.on_complete and table._loads.revision == revision:
            request.on_complete(count)
        if table._loads.revision == revision:
            table.load_completed.emit(count)
        if request.on_success and snapshot is not None and table._loads.revision == revision:
            request.on_success(snapshot)
        return
    if request.clear_on_error:
        table.clear()
        revision += 1
        if table._loads.revision != revision:
            return
    table.set_status("error", message=str(error))
    if table._loads.revision == revision and request.on_error:
        request.on_error(error)
