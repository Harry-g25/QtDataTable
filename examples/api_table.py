"""Load nested JSON from a local demo API. No account or Internet access is needed."""

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from PySide6.QtWidgets import QApplication

from qtdatatable import Column, DataTable, RowData


class DemoApi(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        jobs = [
            {"job_id": 101, "customer": {"name": "Afon"}, "units": "12"},
            {"job_id": 102, "customer": {"name": "Meridian"}, "units": "6"},
            {"job_id": 103, "customer": {"name": "West Mill"}, "units": "9"},
            {"job_id": 104, "customer": {"name": "Quayside"}, "units": "2"},
            {"job_id": 105, "customer": {"name": "North Depot"}, "units": "4"},
        ]
        params = parse_qs(urlsplit(self.path).query)
        size = int(params.get("page_size", ["25"])[0])
        offset = (int(params.get("page", ["1"])[0]) - 1) * size
        payload = {"data": {"items": jobs[offset : offset + size], "total": len(jobs)}}
        body = json.dumps(payload).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def to_record(item: RowData) -> RowData:
    return {"id": item["job_id"], "customer": item["customer"]["name"], "units": int(item["units"])}


if __name__ == "__main__":
    app = QApplication([])
    with ThreadingHTTPServer(("127.0.0.1", 0), DemoApi) as api:
        server = Thread(target=api.serve_forever, daemon=True)
        server.start()
        table = DataTable(
            columns=[Column("customer").title("Customer").stretch(), Column("units").integer()],
            row_key="id",
            loading_overlay=True,
            show_row_count=True,
        )
        table.setWindowTitle("Jobs from a JSON API")
        table.resize(620, 320)
        endpoint = f"http://127.0.0.1:{api.server_port}/jobs"

        table.load_paged_api(endpoint, map_row=to_record, page_size=2, page_sizes=(2, 5))
        table.show()
        try:
            exit_code = app.exec()
        finally:
            table.cancel_load()
            api.shutdown()
            server.join()
    raise SystemExit(exit_code)
