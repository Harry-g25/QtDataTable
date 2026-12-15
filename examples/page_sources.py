"""Alternative worker-side providers for PageController. No service is contacted on import."""

from collections.abc import Callable
from concurrent.futures import CancelledError
from dataclasses import dataclass
from threading import Event
from typing import Any

from qtdatatable import Page, PageRequest, SQLiteSource
from qtdatatable.filters import encode


def sqlalchemy_source(engine: Any) -> SQLiteSource:
    """Reuse a SQLite SQLAlchemy engine pool with the existing field allowlist."""
    return SQLiteSource(
        engine.raw_connection,
        "invoice",
        {"id": "id", "status": "status", "customer": "customer_id"},
        row_key="id",
    )


@dataclass
class RestSource:
    """Supply a requests-compatible session with a trusted search endpoint."""

    session: Any
    url: str

    def fetch_page(self, request: PageRequest, cancelled: Event) -> Page:
        if cancelled.is_set():
            raise CancelledError()
        response = self.session.post(
            self.url,
            json={
                "page": request.page,
                "size": request.size,
                "q": request.search,
                "filters": encode(request.filters),
                "sort": request.sort,
                "totals": request.totals,
            },
            timeout=10,
        )
        response.raise_for_status()
        if cancelled.is_set():
            raise CancelledError()
        payload = response.json()
        return Page(payload["rows"], payload["count"], payload.get("totals", {}))


@dataclass
class RepositorySource:
    """Adapt a repository with a cancellable search method returning rows, count and sums."""

    search: Callable[[PageRequest, Event], tuple[list[dict[str, Any]], int, dict[str, Any]]]

    def fetch_page(self, request: PageRequest, cancelled: Event) -> Page:
        rows, count, sums = self.search(request, cancelled)
        return Page(rows, count, sums)
