# Performance benchmarks

Run the harness from the project root with the benchmark extra installed.

```powershell
python -m pip install -e ".[benchmark]"
python benchmarks/benchmark_table.py
python benchmarks/benchmark_table.py --sizes 10000 100000 --width 20 --repeats 3
python benchmarks/benchmark_table.py --sizes 10000 --profile-sort sort.prof
python -m pstats sort.prof
```

The harness uses a fixed seed and a fresh process for each sample. Its output
reports the median for each operation. The cold and warm search samples use
the same no-match query, with a clear and a matching query between them.
Populate measures validation, copying and widget construction. Paint and
scroll samples process Qt events. Other timings measure the synchronous call.
The scroll p95 is the median of the per-run p95 values for 40 sampled jumps.
Run benchmarks separately from profiling and other CPU-intensive work.
The customer column fills the space left by fixed-width fields. The harness
times selecting all matching rows, selecting the same rows by ID and reading
one raw column separately.

## Windows 11 results

Measured on Windows 11 build 26300, Intel Core Ultra 9 275HX, 31.5 GiB RAM,
Python 3.14.4, and PySide6/Qt 6.12.0 with the offscreen backend. Each result
uses three fresh processes. The before column uses the project review's
100,000-row, 20-column runs on the same machine and a 1100 × 600 viewport.
The review used individual deletions. The current harness uses a single
bulk call for each removal sample.

| 100,000 rows × 20 columns | Before | Current |
| --- | ---: | ---: |
| Sort Decimal currency column | 6,066 ms | 202 ms |
| Clear matching search | 6,295 ms | 275 ms |
| Clear exact column filter | 6,072 ms | 506 ms |
| Select All with zero external selection listeners | 4,873 ms | 22 ms |
| Cold no-match search | 1,483 ms | 1,429 ms |
| Warm no-match search | | 311 ms |
| Delete 100 front rows | 488 ms | 73 ms |
| Delete 100 middle rows | | 78 ms |
| Delete 100 scattered rows | | 820 ms |
| Scroll and process events, p95 | 10.40 ms | 8.58 ms |

The sorted view can now clear filters using its existing order. A change
to the active sort column can still remap the proxy. One such edit at 100,000
rows took 52 ms on this run. A single `update_rows()` call applies multiple
edits with one sort remapping. Scattered deletions require
multiple Qt removal ranges and remain more expensive than contiguous batches.

At 100,000 rows, the input data added about 134 MiB to process RSS. The
table added about 74 MiB by first paint. Process peak working set was
310 MiB across the workload, including the retained input and Qt allocations.
The search cache estimates its storage against a 32 MiB budget. It fills
lazily and reuses raw and formatted search text on later queries.
An observer of `selection_changed` still receives copied records. Measure that
cost if your application routinely selects a large table.

Sorting, filtering, and snapshot preparation run on the GUI thread. Use these
measurements to size an in-memory workload for your application. A cold search
at 100,000 rows can still pause the interface. Worker I/O can prepare records
before handing them to the widget. A query-backed application should apply
global sort and filters at the data source when its response budget requires it.
