"""Worker-side fetching and internal state for DataTable.load_async."""

from collections.abc import Callable, Generator, Iterable, Mapping
from dataclasses import dataclass, field
from threading import Event

from PySide6.QtCore import QObject, Signal

from .model import RowData, RowInput

FetchRows = Callable[[], Iterable[RowInput]]
LoadSuccess = Callable[[list[RowData]], None]
LoadError = Callable[[Exception], None]
LoadResult = list[RowInput] | Exception


class LoadSignals(QObject):
    completed = Signal(object, object)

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
    cancelled: Event = field(default_factory=Event)


@dataclass(slots=True, weakref_slot=True)
class LoadState:
    request: LoadRequest | None = None
    revision: int = 0

    def invalidate(self) -> bool:
        self.revision += 1
        request, self.request = self.request, None
        if request is None:
            return False
        request.cancelled.set()
        return True


def run_load(fetch_rows: FetchRows, cancelled: Event, signals: LoadSignals) -> None:
    """Fetch and exhaust lazy rows without touching the receiving widget."""
    if cancelled.is_set():
        return
    result: LoadResult
    try:
        fetched = fetch_rows()
        if isinstance(fetched, (str, bytes, Mapping)):
            raise TypeError("data must be an iterable of rows")
        iterator = iter(fetched)
        rows: list[RowInput] = []
        try:
            while not cancelled.is_set():
                try:
                    rows.append(next(iterator))
                except StopIteration:
                    break
        finally:
            if isinstance(iterator, Generator):
                iterator.close()
        result = rows
    except Exception as error:
        result = error
    if not cancelled.is_set():
        signals.completed.emit(cancelled, result)
