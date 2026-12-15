"""Read JSON records over HTTP using the standard library."""

import json
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from concurrent.futures import CancelledError
from dataclasses import dataclass, replace
from http.client import HTTPException, HTTPMessage
from threading import Event
from typing import IO, Any, Literal, TypeAlias
from urllib.error import HTTPError, URLError
from urllib.parse import SplitResult, parse_qsl, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .model import RowData, RowInput
from .sources import Page, PageRequest

QueryValue: TypeAlias = str | int | float
QueryParams: TypeAlias = Mapping[str, QueryValue | Sequence[QueryValue]]
MapRow: TypeAlias = Callable[[RowData], RowInput]
JsonPath: TypeAlias = str | Sequence[str]
_ROW_KEYS = ("results", "items", "rows", "records", "data")
_COUNT_KEYS = ("total", "total_count", "totalCount", "total_items", "totalItems", "count")
_PAGE_KEYS = ("total_pages", "totalPages", "page_count", "last_page")
_MISSING = object()


def _keys(path: JsonPath | None) -> tuple[str, ...]:
    keys = tuple(path.split(".") if isinstance(path, str) else path or ())
    if any(not isinstance(key, str) or not key for key in keys):
        raise ValueError("JSON paths must contain nonempty object keys")
    return keys


def _lookup(payload: Any, path: tuple[str, ...]) -> Any:
    for key in path:
        if not isinstance(payload, dict) or key not in payload:
            return _MISSING
        payload = payload[key]
    return payload


def _metadata(payload: Any, keys: tuple[str, ...]) -> Any:
    prefixes = (
        (),
        ("pagination",),
        ("meta", "pagination"),
        ("meta",),
        ("data", "pagination"),
        ("data", "meta"),
        ("data",),
    )
    for key in keys:
        for prefix in prefixes:
            value = _lookup(payload, (*prefix, key))
            if value is not _MISSING:
                return value
    return _MISSING


@dataclass(frozen=True, slots=True)
class ApiPagination:
    """Map a table page request to the names and numbering used by a JSON API."""

    mode: Literal["page", "offset"] = "page"
    page_param: str = "page"
    size_param: str | None = "page_size"
    first_page: int = 1
    count_path: JsonPath | None = None
    pages_path: JsonPath | None = None
    count_header: str | None = "X-Total-Count"
    query_params: Callable[[PageRequest], QueryParams] | None = None

    def __post_init__(self) -> None:
        if self.mode not in ("page", "offset"):
            raise ValueError("API pagination mode must be 'page' or 'offset'")
        if not self.page_param or self.size_param == "" or self.page_param == self.size_param:
            raise ValueError("Use distinct API pagination parameter names")
        if type(self.first_page) is not int or self.first_page < 0:
            raise ValueError("first_page must be a non-negative integer")
        for name in ("count_path", "pages_path"):
            path = getattr(self, name)
            if path is not None:
                keys = _keys(path)
                if not keys:
                    raise ValueError(f"{name} must identify a JSON field")
                object.__setattr__(self, name, keys)


class ApiLoadError(RuntimeError):
    """A request, JSON response or row conversion failed. status is the HTTP code if known."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def _origin(url: SplitResult) -> tuple[str, str | None, int]:
    port = url.port if url.port is not None else 443 if url.scheme == "https" else 80
    return url.scheme, url.hostname, port


class _SameOriginRedirects(HTTPRedirectHandler):
    def redirect_request(
        self, req: Request, fp: IO[bytes], code: int, msg: str, headers: HTTPMessage, newurl: str
    ) -> Request | None:
        try:
            target = urlsplit(newurl)
            allowed = target.username is None and _origin(target) == _origin(urlsplit(req.full_url))
        except ValueError as error:
            fp.close()
            raise ApiLoadError("API redirect URL is invalid", status=code) from error
        if not allowed:
            fp.close()
            raise ApiLoadError("API redirect changed origin", status=code)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class JsonApiSource:
    """Configure a JSON GET endpoint whose records can be fetched in a worker."""

    def __init__(
        self,
        url: str,
        *,
        rows_path: str | Sequence[str] | None = None,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
        map_row: MapRow | None = None,
        timeout: float = 10.0,
    ) -> None:
        """Use a top-level array or find a nested array by its object keys."""
        address = urlsplit(url)
        if (
            address.scheme not in ("http", "https")
            or not address.hostname
            or address.username is not None
            or address.fragment
        ):
            raise ValueError("Use an HTTP or HTTPS API URL without credentials or a fragment")
        _origin(address)  # Validate the explicit port before starting a worker.
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("API timeout must be positive and finite")
        self._path = _keys(rows_path)
        query = urlencode(params, doseq=True) if params else ""
        self._url = address._replace(query="&".join(filter(None, (address.query, query)))).geturl()
        self._headers = {"Accept": "application/json"}
        self._headers.update({key.capitalize(): value for key, value in (headers or {}).items()})
        self._map_row = map_row
        self._timeout = timeout

    def fetch_rows(self) -> Iterator[RowInput]:
        """Fetch and map JSON objects. Iterate in a worker when used with a GUI."""
        payload, headers, status = self._read_json(self._url)
        yield from self._rows(payload, status)

    def _read_json(self, url: str) -> tuple[Any, HTTPMessage, int]:
        request = Request(url, headers=self._headers)
        try:
            with build_opener(_SameOriginRedirects()).open(
                request, timeout=self._timeout
            ) as response:
                try:
                    payload = json.load(response)
                except ValueError as error:
                    raise ApiLoadError(
                        "API response is not valid JSON", status=response.status
                    ) from error
                return payload, response.headers, response.status
        except HTTPError as error:
            with error:
                raise ApiLoadError(
                    f"API request returned HTTP {error.code}", status=error.code
                ) from error
        except (OSError, HTTPException) as error:
            reason = error.reason if isinstance(error, URLError) else error
            message = (
                "API request timed out"
                if isinstance(reason, TimeoutError)
                else "API request failed"
            )
            raise ApiLoadError(message) from error

    def _rows(self, payload: Any, status: int, *, discover: bool = False) -> Iterator[RowInput]:
        if discover and not self._path and isinstance(payload, dict):
            for prefix in ((), ("data",)):
                for key in _ROW_KEYS:
                    candidate = _lookup(payload, (*prefix, key))
                    if isinstance(candidate, list):
                        payload = candidate
                        break
                else:
                    continue
                break
        for key in self._path:
            if not isinstance(payload, dict) or key not in payload:
                raise ApiLoadError(f"API response is missing object key {key!r}", status=status)
            payload = payload[key]
        if not isinstance(payload, list):
            raise ApiLoadError("API response must contain an array of objects", status=status)
        for number, row in enumerate(payload, 1):
            if not isinstance(row, dict):
                raise ApiLoadError(f"API row {number} must be an object", status=status)
            if self._map_row is not None:
                try:
                    row = self._map_row(row)
                except Exception as error:
                    raise ApiLoadError(
                        f"Could not convert API row {number}", status=status
                    ) from error
            yield row


class JsonApiPageSource(JsonApiSource):
    """Fetch numbered or offset JSON pages for PageController."""

    def __init__(
        self,
        url: str,
        *,
        pagination: ApiPagination | None = None,
        rows_path: JsonPath | None = None,
        params: QueryParams | None = None,
        headers: Mapping[str, str] | None = None,
        map_row: Callable[[RowData], RowData] | None = None,
        timeout: float = 10.0,
    ) -> None:
        super().__init__(
            url,
            rows_path=rows_path,
            params=params,
            headers=headers,
            map_row=map_row,
            timeout=timeout,
        )
        self._pagination = pagination if pagination is not None else ApiPagination()

    def _request(self, query: PageRequest, cancelled: Event) -> tuple[Any, HTTPMessage, int]:
        if cancelled.is_set():
            raise CancelledError()
        config = self._pagination
        if (
            query.search or query.filters or query.sort or query.totals
        ) and not config.query_params:
            raise ValueError(
                "Configure query_params to send global filters, sorts, search or totals"
            )
        params = dict(config.query_params(query)) if config.query_params else {}
        params[config.page_param] = (
            query.page * query.size if config.mode == "offset" else query.page + config.first_page
        )
        if config.size_param is not None:
            params[config.size_param] = query.size
        address = urlsplit(self._url)
        existing = [
            (k, v) for k, v in parse_qsl(address.query, keep_blank_values=True) if k not in params
        ]
        encoded = urlencode([*existing, *params.items()], doseq=True)
        result = self._read_json(address._replace(query=encoded).geturl())
        if cancelled.is_set():
            raise CancelledError()
        return result

    def fetch_page(self, request: PageRequest, cancelled: Event) -> Page:
        """Fetch one page. With only a page count, read the final page to derive the row count."""
        payload, headers, status = self._request(request, cancelled)
        config = self._pagination
        rows = self._page_rows(payload, status, cancelled)
        if config.count_path is not None:
            count = _lookup(payload, _keys(config.count_path))
            count = _integer(count, "total row count at count_path", status)
        elif config.pages_path is not None:
            count = self._count_from_pages(request, payload, status, len(rows), cancelled)
        else:
            count = headers.get(config.count_header) if config.count_header else None
            if count is not None:
                count = _integer(count, "total row count in the response header", status)
            else:
                count = _metadata(payload, _COUNT_KEYS)
                if count is _MISSING:
                    count = self._count_from_pages(request, payload, status, len(rows), cancelled)
                else:
                    count = _integer(count, "total row count", status)
        totals = _lookup(payload, ("totals",))
        if request.totals and (not isinstance(totals, dict) or set(request.totals) - totals.keys()):
            raise ApiLoadError("API response is missing requested totals", status=status)
        return Page(rows, count, totals if isinstance(totals, dict) else {})

    def _count_from_pages(
        self, request: PageRequest, payload: Any, status: int, length: int, cancelled: Event
    ) -> int:
        path = self._pagination.pages_path
        pages = (
            _lookup(payload, _keys(path)) if path is not None else _metadata(payload, _PAGE_KEYS)
        )
        pages = _integer(pages, "total row or page count", status)
        if pages == 0:
            return 0
        last = pages - 1
        if request.page != last:
            final, _, final_status = self._request(replace(request, page=last), cancelled)
            length = len(self._page_rows(final, final_status, cancelled))
        if (not length and pages > 1) or length > request.size:
            raise ApiLoadError("Final API page has an invalid number of rows", status=status)
        return last * request.size + length

    def _page_rows(self, payload: Any, status: int, cancelled: Event) -> list[RowData]:
        rows = []
        for row in self._rows(payload, status, discover=True):
            if cancelled.is_set():
                raise CancelledError()
            if not isinstance(row, Mapping):
                raise ApiLoadError("Paged API rows must map field keys to values", status=status)
            rows.append(dict(row))
        return rows


def _integer(value: Any, label: str, status: int) -> int:
    if isinstance(value, str) and value.isascii() and value.isdecimal():
        try:
            value = int(value)
        except ValueError:
            pass
    if type(value) is not int or value < 0:
        raise ApiLoadError(f"API response needs a non-negative {label}", status=status)
    return value
