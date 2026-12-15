"""Repeatable Qt benchmarks. Each measured sample runs in a fresh process."""

import argparse
import cProfile
import json
import os
import platform
import random
import statistics
import subprocess
import sys
from collections.abc import Callable
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from time import perf_counter, sleep
from typing import Any

import psutil
import PySide6
from PySide6.QtCore import qVersion
from PySide6.QtWidgets import QApplication, QMenu, QTableView

from qtdatatable import DataTable
from qtdatatable.menus import populate_values

SIZES = (100, 1000, 10_000, 50_000, 100_000)
COLUMNS = [
    {"key": "id", "title": "Job", "width": 88},
    {"key": "customer"},
    {"key": "status", "type": "badge", "width": 132},
    {"key": "balance", "type": "currency", "width": 108},
    {"key": "due", "type": "date", "width": 108},
    {"key": "progress", "type": "percentage", "width": 84},
]


def make_rows(size: int, start: int = 0) -> list[dict[str, Any]]:
    randomizer = random.Random(2026 + start)
    states = ("Pending", "Completed", "In Progress", "Failed")
    return [
        {
            "id": index,
            "customer": f"Customer {index % 1000:04}",
            "status": states[index % len(states)],
            "balance": Decimal(randomizer.randint(-100_000, 5_000_000)) / 100,
            "due": date(2026, 1, 1) + timedelta(days=index % 365),
            "progress": Decimal(index % 101) / 100,
        }
        for index in range(start, start + size)
    ]


def dataset(
    size: int, width: int, start: int = 0
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Build the fixed-seed workload with optional extra searchable fields."""
    columns = [dict(column) for column in COLUMNS]
    rows = make_rows(size, start)
    for j in range(len(columns), width):
        key = f"field_{j}"
        kind = ("text", "integer", "boolean", "text")[j % 4]
        columns.append({"key": key, "type": kind, "width": 128})
        for i, row in enumerate(rows, start):
            value: str | int | bool
            if kind == "text":
                value = f"Region {i % 12} team {j}"
            elif kind == "boolean":
                value = bool(i % 2)
            else:
                value = i % 10_000
            row[key] = None if i % 37 == 0 else value
    return columns, rows


def _seconds(operation: Callable[[], object]) -> float:
    start = perf_counter()
    operation()
    return perf_counter() - start


def measure(
    size: int, profile: Path | None, width: int = 6, progress: bool = False
) -> dict[str, float]:
    app = QApplication([])
    process = psutil.Process()
    initial_rss = process.memory_info().rss
    started = perf_counter()
    columns, rows = dataset(size, width)
    if progress:
        columns[5]["presentation"] = "progress"
    metrics = {"prepare_ms": 1000 * (perf_counter() - started)}
    baseline = process.memory_info().rss
    metrics["input_rss_mib"] = (baseline - initial_rss) / (1024**2)

    started = perf_counter()
    table = DataTable(
        columns=columns,
        data=rows,
        row_key="id",
        alternating_rows=True,
        selection_mode="multiple",
        stretch_columns=True,
    )
    metrics["population_ms"] = 1000 * (perf_counter() - started)
    table.resize(*((850, 420) if width == 6 else (1100, 600)))
    view = table.findChild(QTableView)
    assert view is not None

    def render() -> None:
        table.show()
        app.processEvents()

    metrics["first_paint_ms"] = 1000 * _seconds(render)
    metrics["population_rss_mib"] = (process.memory_info().rss - baseline) / (1024**2)

    def scroll() -> None:
        view.scrollToBottom()
        app.processEvents()

    metrics["scroll_paint_ms"] = 1000 * _seconds(scroll)
    scroll_samples = []
    bar = view.verticalScrollBar()
    for position in random.Random(2026).sample(range(1000), 40):
        start = perf_counter()
        bar.setValue(round(bar.maximum() * position / 999))
        app.processEvents()
        scroll_samples.append(1000 * (perf_counter() - start))
    metrics["scroll_p95_ms"] = sorted(scroll_samples)[37]
    metrics["select_all_ms"] = 1000 * _seconds(table.select_all)
    table.clear_selection()
    metrics["select_ids_ms"] = 1000 * _seconds(lambda: table.select_rows(range(size)))
    table.clear_selection()
    metrics["read_column_ms"] = 1000 * _seconds(lambda: table.get_column_values("balance"))
    if profile is not None:
        profiler = cProfile.Profile()
        profiler.runcall(table.sort_by, "balance")
        profiler.dump_stats(profile)
    else:
        metrics["sort_ms"] = 1000 * _seconds(lambda: table.sort_by("balance"))
    assert table.row_count(visible=True) == size
    metrics["cold_search_miss_ms"] = 1000 * _seconds(lambda: table.search("not-found-no-match"))
    assert table.row_count(visible=True) == 0
    metrics["search_rss_mib"] = (process.memory_info().rss - baseline) / (1024**2)
    metrics["clear_miss_ms"] = 1000 * _seconds(table.clear_search)
    metrics["search_ms"] = 1000 * _seconds(lambda: table.search("Customer 00"))
    assert table.row_count(visible=True) == (size // 1000) * 100 + min(size % 1000, 100)
    metrics["clear_search_ms"] = 1000 * _seconds(table.clear_search)
    metrics["warm_search_miss_ms"] = 1000 * _seconds(lambda: table.search("not-found-no-match"))
    assert table.row_count(visible=True) == 0
    table.clear_search()
    metrics["warm_reverse_sort_ms"] = 1000 * _seconds(
        lambda: table.sort_by("balance", ascending=False)
    )
    metrics["filter_ms"] = 1000 * _seconds(lambda: table.set_filter("status", "Completed"))
    assert table.row_count(visible=True) == (size + 2) // 4
    metrics["clear_filter_ms"] = 1000 * _seconds(table.clear_filters)
    _, addition = dataset(min(1000, max(10, size // 10)), width, size)
    metrics["bulk_insert_ms"] = 1000 * _seconds(lambda: table.add_rows(addition))
    assert table.row_count(visible=True) == size + len(addition)
    metrics["update_ms"] = 1000 * _seconds(lambda: table.update_row(0, {"balance": Decimal("-1")}))
    updated = {row: {"balance": Decimal(-row)} for row in range(min(size, 100))}
    metrics["bulk_update_ms"] = 1000 * _seconds(lambda: table.update_rows(updated))
    front = min(size, 100)
    metrics["bulk_front_delete_ms"] = 1000 * _seconds(lambda: table.delete_rows(range(front)))
    end = size + len(addition)
    middle = (front + end) // 2
    middle_stop = min(middle + 100, end)
    metrics["bulk_middle_delete_ms"] = 1000 * _seconds(
        lambda: table.delete_rows(range(middle, middle_stop))
    )
    removed_in_middle = middle_stop - middle
    survivors = end - front - removed_in_middle
    sample = random.Random(2026).sample(range(front, front + survivors), min(100, survivors))
    scattered = [row if row < middle else row + removed_in_middle for row in sample]
    metrics["bulk_scattered_delete_ms"] = 1000 * _seconds(lambda: table.delete_rows(scattered))
    assert table.row_count(visible=True) == survivors - len(scattered)
    memory = process.memory_info()
    metrics["final_rss_mib"] = (memory.rss - baseline) / (1024**2)
    metrics["peak_working_set_mib"] = getattr(memory, "peak_wset", memory.rss) / (1024**2)
    metrics["snapshot_ms"] = 1000 * _seconds(table.get_data)
    table.clear_sort()
    for incremental in (False, True):
        mode = "incremental" if incremental else "atomic"
        completed: list[int] = []
        errors: list[Exception] = []
        started = last = perf_counter()
        worker = table.load_async(
            lambda: rows,
            on_complete=completed.append,
            on_error=errors.append,
            incremental=incremental,
        )
        longest = 0.0
        while not completed and not errors:
            app.processEvents()
            now = perf_counter()
            longest = max(longest, now - last)
            last = now
            if now - started > 180:
                raise TimeoutError(mode)
            sleep(0.001)
        worker.join()
        if errors:
            raise errors[0]
        assert completed == [size]
        metrics[mode + "_load_ms"] = 1000 * (last - started)
        metrics[mode + "_event_gap_ms"] = 1000 * longest
    finished: list[int] = []
    table.search_finished.connect(lambda query, count: finished.append(count))
    started = last = perf_counter()
    worker = table.search_async("not-found-no-match")
    metrics["async_return_ms"] = 1000 * (perf_counter() - started)
    longest = 0.0
    while not finished:
        app.processEvents()
        now = perf_counter()
        longest = max(longest, now - last)
        last = now
        if now - started > 180:
            raise TimeoutError("async search")
        sleep(0.001)
    worker.join()
    assert finished == [0]
    metrics["async_search_ms"] = 1000 * (last - started)
    metrics["async_event_gap_ms"] = 1000 * longest
    table.clear_search()
    menu = QMenu(table)
    metrics["id_menu_ms"] = 1000 * _seconds(lambda: populate_values(table, menu, "id"))
    metrics["group_ms"] = 1000 * _seconds(lambda: table.group_by("status", subtotal="balance"))
    table.close()
    return metrics


def machine() -> dict[str, Any]:
    processor = platform.processor() or platform.machine()
    if sys.platform == "win32":
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0"
        ) as key:
            processor = winreg.QueryValueEx(key, "ProcessorNameString")[0].strip()
    return {
        "os": platform.platform(),
        "cpu": processor,
        "cores": psutil.cpu_count(logical=False),
        "threads": psutil.cpu_count(),
        "ram_gib": round(psutil.virtual_memory().total / (1024**3), 1),
        "python": platform.python_version(),
        "pyside": PySide6.__version__,
        "qt": qVersion(),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--sizes", nargs="+", type=int, default=SIZES)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--width", type=int, default=6)
    parser.add_argument(
        "--progress", action="store_true", help="Paint slim bars alongside percentages"
    )
    parser.add_argument("--platform", default="offscreen")
    parser.add_argument("--profile-sort", type=Path, help="Write cProfile data for one sample")
    parser.add_argument("--sample", type=int, help=argparse.SUPPRESS)
    parser.add_argument("--budgets", type=Path, help="Check median metrics against a JSON budget")
    args = parser.parse_args()
    if args.repeats < 1 or min(args.sizes) < 4 or args.width < len(COLUMNS):
        parser.error("Use positive repeats, at least 4 rows and at least 6 columns")
    os.environ["QT_QPA_PLATFORM"] = args.platform
    if sys.platform == "win32" and args.platform == "offscreen":
        os.environ.setdefault("QT_QPA_FONTDIR", str(Path(os.environ["WINDIR"]) / "Fonts"))
    if args.sample is not None:
        print(json.dumps(measure(args.sample, args.profile_sort, args.width, args.progress)))
    elif args.profile_sort is not None:
        if len(args.sizes) != 1:
            parser.error("--profile-sort requires exactly one size")
        measure(args.sizes[0], args.profile_sort, args.width, args.progress)
    else:
        print(
            json.dumps(
                {
                    **machine(),
                    "platform": args.platform,
                    "repeats": args.repeats,
                    "progress": args.progress,
                }
            ),
            flush=True,
        )
        for size in args.sizes:
            command = [
                sys.executable,
                __file__,
                "--sample",
                str(size),
                "--platform",
                args.platform,
                "--width",
                str(args.width),
            ]
            if args.progress:
                command.append("--progress")
            runs = [json.loads(subprocess.check_output(command)) for _ in range(args.repeats)]
            medians = {
                metric: round(statistics.median(run[metric] for run in runs), 3)
                for metric in runs[0]
            }
            print(json.dumps({"rows": size, "columns": args.width, **medians}), flush=True)
            if args.budgets:
                limits = json.loads(args.budgets.read_text(encoding="utf-8"))
                if (size, args.width) != (limits["rows"], limits["columns"]):
                    parser.error("Workload differs from the budget file")
                failures = [
                    f"{name} {medians[name]} exceeds {limit}"
                    for name, limit in limits["maximum"].items()
                    if medians[name] > limit
                ]
                if failures:
                    raise SystemExit("\n".join(failures))


if __name__ == "__main__":
    main()
