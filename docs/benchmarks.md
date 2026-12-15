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

## macOS comparison, 14 December 2026

Measured on macOS 27.2.1 arm64 with eight cores, 8 GiB RAM, Python 3.14.7
and PySide6/Qt 6.12.1 using Qt offscreen. The first two columns compare
commit `05e2194` and the working tree with identical seed, inputs, 1100 × 600
widget and 20 columns. Values are medians of three fresh processes. The last
column enables the new progress bar beside each percentage. All runs include
badges. The previous harness did not measure loads or snapshots.

```sh
python benchmarks/benchmark_table.py --sizes 10000 --width 20 --repeats 3
python benchmarks/benchmark_table.py --sizes 10000 --width 20 --repeats 3 --progress
python benchmarks/benchmark_table.py --sizes 100000 --width 20 --repeats 1 --progress
```

| 10,000 rows | Before | Current | With progress bars |
| --- | ---: | ---: | ---: |
| Populate, ms | 212.25 | 176.41 | 170.29 |
| First paint, ms | 17.96 | 27.80 | 25.48 |
| Table RSS after first paint, MiB | 34.59 | 37.78 | 37.70 |
| Scroll p95, ms | 12.06 | 9.78 | 10.02 |
| Currency sort, ms | 15.42 | 17.62 | 17.57 |
| Cold search miss, ms | 1179.14 | 108.83 | 109.32 |
| Warm search miss, ms | 13.37 | 11.95 | 11.79 |
| Exact filter, ms | 14.99 | 14.57 | 14.44 |
| Delete 100 scattered records, ms | 85.29 | 13.20 | 13.17 |
| Snapshot after deletions, ms | — | 12.83 | 13.21 |
| Atomic load / longest event gap, ms | — | 61.90 / 43.51 | 62.70 / 43.83 |
| Incremental load / longest event gap, ms | — | 102.56 / 26.90 | 104.42 / 27.43 |

The first paint and currency sort took longer in this comparison. The table
also retains accepted records for change tracking. The event gap measures
the longest interval between event-loop samples while loading the original
input, including a 1 ms polling delay and thread scheduling. Incremental
delivery used batches of 1,000 with two buffer slots. On macOS the working
set field falls back to current RSS. The RSS figures exclude input creation.

A separate **single sample** at 100,000 rows with progress bars measured
10.13 ms scroll p95, 1,168 ms cold search, 264 ms warm search, 135 ms
scattered deletion and 179 ms snapshot time. Atomic loading took 482 ms
with an 89 ms maximum gap. Incremental loading took 925 ms with a 37 ms
maximum gap. These figures describe this machine and backend only.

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

## Search responsiveness and performance checks, 15 December 2026

The following medians use three fresh processes per size, Qt offscreen,
macOS 27.2.1 arm64, eight cores, 8 GiB RAM, Python 3.14.7 and Qt/PySide6
6.12.1. Both runs use 20 columns, badges and progress bars.

| Operation | 10,000 rows | 100,000 rows |
| --- | ---: | ---: |
| Return from `search_async` | 2.32 ms | 2.31 ms |
| Async search until applied | 180 ms | 1,802 ms |
| Longest event gap during async search | 11.2 ms | 83.2 ms |
| Synchronous cold miss | 110 ms | 1,141 ms |
| Build ID filter menu | 7.5 ms | 90.8 ms |
| Group by status with subtotals | 13.8 ms | 120.0 ms |
| Scroll p95 | 13.1 ms | 9.9 ms |
| Sort currency | 17.8 ms | 199.4 ms |

Before batching, one local 100,000-row probe spent 1,096 ms preparing the
snapshot before returning from the async call. Batching trades total
elapsed time for more opportunities to handle input. The event gap
includes applying the final result to the proxy. The harness polls with a
1 ms sleep. The menu measurement covers population before showing it.
The grouping measurement covers initial summaries with groups collapsed.

```sh
python benchmarks/benchmark_table.py --sizes 10000 --width 20 --repeats 3 --progress --budgets benchmarks/budgets.json
python benchmarks/benchmark_table.py --sizes 100000 --width 20 --repeats 3 --progress
```

The Linux checks use the first command. The budget file specifies
upper bounds for the median of selected operations. These are generous
guards against major regressions across shared runners. For small changes
compare runs on the same machine and Qt version. Inspect the full JSON
output before adjusting a limit. Use the optional benchmark workflow
to gather larger Windows runs.
