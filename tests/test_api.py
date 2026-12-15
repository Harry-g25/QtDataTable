"""Check the HTTP adapter through the widget's normal loading path."""

import json
from http.client import IncompleteRead
from io import BytesIO
from threading import Event, get_ident
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit
from urllib.request import Request

import pytest

from qtdatatable import (
    ApiLoadError,
    ApiPagination,
    Column,
    DataTable,
    JsonApiSource,
    LoadConflictError,
    PageRequest,
    api,
)


class Response(BytesIO):
    status = 200
    headers = {}


class Endpoint:
    def __init__(self):
        self.requests = []
        self.opened = Event()
        self.proceed = Event()
        self.proceed.set()
        self.response = b"[]"
        self.error = None

    def open(self, request, timeout):
        self.requests.append((request, timeout, get_ident()))
        self.opened.set()
        assert self.proceed.wait(3)
        if self.error is not None:
            raise self.error
        body = self.response(request) if callable(self.response) else self.response
        return Response(body)


@pytest.fixture
def endpoint(monkeypatch):
    server = Endpoint()
    monkeypatch.setattr(api, "build_opener", lambda *handlers: server)
    return server


@pytest.fixture
def jobs(qtbot):
    table = DataTable(
        columns=[Column("name"), Column("qty").integer()],
        row_key="id",
        data=[{"id": 0, "name": "Existing", "qty": 1}],
    )
    qtbot.addWidget(table)
    return table


def test_api_load_maps_nested_rows_on_worker_and_refreshes(endpoint, jobs, qtbot):
    endpoint.response = json.dumps(
        {"data": {"items": [{"job_id": 5, "customer": {"name": "Afon"}, "qty": "7"}]}}
    ).encode()
    callback_threads = []
    mapper_threads = []
    params = {"customer": "Afon & Co", "status": ["open", "new"]}
    headers = {"authorization": "Bearer example", "accept": "application/vnd.jobs+json"}

    def map_job(item):
        mapper_threads.append(get_ident())
        return {"id": item["job_id"], "name": item["customer"]["name"], "qty": int(item["qty"])}

    with qtbot.waitSignal(jobs.load_completed) as signal:
        worker = jobs.load_api(
            "https://example.test/jobs?limit=10",
            rows_path="data.items",
            params=params,
            headers=headers,
            map_row=map_job,
            timeout=2,
            on_complete=lambda n: callback_threads.append(get_ident()),
        )
    assert signal.args == [1]
    assert jobs.get_row(5) == {"id": 5, "name": "Afon", "qty": 7}
    assert not jobs.has_changes()
    request, timeout, thread = endpoint.requests[0]
    assert parse_qs(urlsplit(request.full_url).query) == {
        "limit": ["10"],
        "customer": ["Afon & Co"],
        "status": ["open", "new"],
    }
    assert request.headers == {
        "Accept": "application/vnd.jobs+json",
        "Authorization": "Bearer example",
    }
    assert timeout == 2 and thread == worker.ident != get_ident()
    assert mapper_threads == [thread] and callback_threads == [get_ident()]

    params.clear()
    headers.clear()
    endpoint.response = b'{"data":{"items":[]}}'
    with qtbot.waitSignal(jobs.load_completed):
        jobs.refresh()
    assert jobs.row_count() == 0
    assert endpoint.requests[-1][0].full_url == request.full_url
    assert endpoint.requests[-1][0].headers == request.headers


@pytest.mark.parametrize(
    ("payload", "error", "message", "status"),
    [
        (b"<html>", None, "valid JSON", 200),
        (b"{}", None, "missing object key", 200),
        (b'{"items":null}', None, "array of objects", 200),
        (b'{"items":[{"id":1},false]}', None, "row 2", 200),
        (b'{"items":[{"id":1},{"id":1}]}', None, "Duplicate row ID", None),
        (
            b"",
            HTTPError("https://example.test/?secret=private", 503, "private", {}, BytesIO()),
            "HTTP 503",
            503,
        ),
        (b"", URLError(TimeoutError()), "timed out", None),
        (b"", IncompleteRead(b"short"), "request failed", None),
    ],
)
def test_api_failures_keep_rows(endpoint, jobs, qtbot, payload, error, message, status):
    endpoint.response, endpoint.error = payload, error
    errors = []
    jobs.load_api("https://example.test/jobs", rows_path="items", on_error=errors.append)
    qtbot.waitUntil(lambda: bool(errors))
    assert message in str(errors[0]) and "private" not in str(errors[0])
    assert getattr(errors[0], "status", None) == status
    assert jobs.get_row_ids() == [0]


def test_api_cancel_and_edit_conflicts(endpoint, jobs, qtbot):
    endpoint.response = b'[{"id":5,"name":"New"}]'
    endpoint.proceed.clear()
    worker = jobs.load_api("https://example.test/jobs")
    assert endpoint.opened.wait(3)
    jobs.cancel_load()
    endpoint.proceed.set()
    qtbot.waitUntil(lambda: not worker.is_alive())
    assert jobs.get_row_ids() == [0]

    endpoint.opened.clear()
    endpoint.proceed.clear()
    with qtbot.waitSignal(jobs.load_conflict):
        jobs.refresh()
        assert endpoint.opened.wait(3)
        jobs.set_cell(0, "name", "Local edit")
        endpoint.proceed.set()
    assert jobs.get_cell(0, "name") == "Local edit"
    with pytest.raises(LoadConflictError):
        jobs.refresh()
    with qtbot.waitSignal(jobs.load_completed):
        jobs.refresh(conflict_policy="replace")
    assert jobs.get_row_ids() == [5]


def test_reusable_source_and_row_conversion_error(endpoint):
    endpoint.response = b'{"data.items":[{"id":5,"qty":"2"}]}'
    source = JsonApiSource("https://example.test", rows_path=["data.items"])
    assert list(source.fetch_rows()) == [{"id": 5, "qty": "2"}]
    source = JsonApiSource(
        "https://example.test", rows_path=["data.items"], map_row=lambda row: {"id": row["missing"]}
    )
    with pytest.raises(ApiLoadError, match="convert API row 1") as failure:
        list(source.fetch_rows())
    assert isinstance(failure.value.__cause__, KeyError)


def test_redirects_only_follow_the_same_origin():
    handler = api._SameOriginRedirects()
    request = Request("https://example.test/jobs", headers={"Authorization": "Bearer example"})
    redirected = handler.redirect_request(
        request, None, 302, "", {}, "https://example.test:443/jobs/"
    )
    assert redirected.headers["Authorization"] == "Bearer example"
    for target in ("http://example.test/jobs", "https://other.test/jobs"):
        response = BytesIO()
        with pytest.raises(ApiLoadError, match="changed origin"):
            handler.redirect_request(request, response, 302, "", {}, target)
        assert response.closed


def test_endpoint_only_discovers_rows_and_count_and_paginates_on_demand(endpoint, jobs, qtbot):
    def fetch(request):
        query = parse_qs(urlsplit(request.full_url).query)
        number = int(query["page"][0])
        size = int(query["page_size"][0])
        start = (number - 1) * size
        return json.dumps(
            {
                "results": [{"id": i} for i in range(start, min(start + size, 53))],
                "pagination": {"total": 53},
            }
        ).encode()

    endpoint.response = fetch
    with qtbot.waitSignal(jobs.load_completed):
        pages = jobs.load_paged_api("https://example.test/jobs")
    assert pages.current.count == 53 and jobs.get_row_ids() == list(range(25))
    assert len(endpoint.requests) == 1
    assert pages._pager.summary.text() == "Page 1 of 3 · 53 rows"
    assert not pages._pager.previous.isEnabled()
    with qtbot.waitSignal(pages.page_changed):
        pages._pager.next.click()
    assert jobs.get_row_ids() == list(range(25, 50))
    with qtbot.waitSignal(pages.page_changed):
        pages._pager.previous.click()
    assert len(endpoint.requests) == 2
    with qtbot.waitSignal(pages.page_changed):
        pages._pager.resize_page(pages._pager.size_box.findData(50))
    assert pages.request.size == 50 and jobs.row_count() == 50
    with qtbot.waitSignal(pages.page_changed):
        pages._pager.next.click()
    assert jobs.get_row_ids() == [50, 51, 52] and not pages._pager.next.isEnabled()
    with qtbot.waitSignal(pages.page_changed):
        jobs.refresh()
    assert pages.request.page == 1 and len(endpoint.requests) == 5

    endpoint.response = b'[{"id":99}]'
    with qtbot.waitSignal(jobs.load_completed):
        jobs.load_api("https://example.test/other")
    assert jobs.get_row_ids() == [99] and pages._pager.isHidden()


def test_custom_offset_mapping_and_controls(endpoint, jobs, qtbot):
    def fetch(request):
        query = parse_qs(urlsplit(request.full_url).query)
        assert query["active"] == ["true"]
        assert query["max"] == ["2"]
        assert query["skip"] in (["0"], ["2"])
        ids = [4, 5] if query["skip"] == ["0"] else [6]
        return json.dumps({"payload": {"jobs": [{"job_id": n} for n in ids], "all": "3"}}).encode()

    endpoint.response = fetch
    config = ApiPagination(
        mode="offset",
        page_param="skip",
        size_param="max",
        count_path="payload.all",
        query_params=lambda request: {"q": request.search},
    )
    with qtbot.waitSignal(jobs.load_completed):
        pages = jobs.load_paged_api(
            "https://example.test/jobs?skip=100&active=true",
            rows_path="payload.jobs",
            map_row=lambda row: {"id": row["job_id"]},
            pagination=config,
            page_size=2,
            cache_pages=0,
            show_pagination=False,
        )
    assert pages._pager is None
    pages.show_pagination(None, show_navigation=False, show_count=False, show_refresh=True)
    assert pages._pager.size_box.isHidden() and pages._pager.next.isHidden()
    assert pages._pager.summary.isHidden() and not pages._pager.refresh.isHidden()
    with qtbot.waitSignal(pages.page_changed):
        pages.load(PageRequest(page=1, size=2, search="board"))
    assert jobs.get_row_ids() == [6] and "q=board" in endpoint.requests[-1][0].full_url
    assert not pages._cache


def test_page_count_metadata_uses_final_page_without_loading_all_pages(endpoint, jobs, qtbot):
    def fetch(request):
        number = int(parse_qs(urlsplit(request.full_url).query)["index"][0])
        ids = [1, 2] if number == 0 else [9]
        return json.dumps({"items": [{"id": n} for n in ids], "paging": {"pages": 5}}).encode()

    endpoint.response = fetch
    with qtbot.waitSignal(jobs.load_completed):
        pages = jobs.load_paged_api(
            "https://example.test/jobs",
            pagination=ApiPagination(
                page_param="index", size_param=None, first_page=0, pages_path="paging.pages"
            ),
            page_size=2,
        )
    assert jobs.get_row_ids() == [1, 2] and pages.current.count == 9
    assert [urlsplit(r.full_url).query for r, *_ in endpoint.requests] == ["index=0", "index=4"]
    assert pages._pager.size_box.isHidden()
    jobs.set_data([{"id": 100}])
    assert pages._pager.isHidden() and jobs.get_row_ids() == [100]


def test_failed_page_preserves_committed_rows_and_navigation(endpoint, jobs, qtbot):
    endpoint.response = b'{"items":[{"id":1},{"id":2}],"total":4}'
    errors = []
    with qtbot.waitSignal(jobs.load_completed):
        pages = jobs.load_paged_api(
            "https://example.test/jobs", page_size=2, on_error=errors.append
        )
    endpoint.response = b'{"items":[{"id":3}],"total":4}'
    pages._pager.next.click()
    qtbot.waitUntil(lambda: bool(errors))
    assert "expected 2" in str(errors[0])
    assert jobs.get_row_ids() == [1, 2] and pages.request.page == 0
    assert pages._pager.next.isEnabled()
