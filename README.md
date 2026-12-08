# Case Study 131 — Range Queries with Lazy Propagation

Two Python implementations of range add and range sum on an integer
utility-meter array, compared with a reproducible benchmark:

| Operation | Meaning |
| --- | --- |
| `range_add(l, r, delta)` | Add `delta` to every meter in `[l, r]` |
| `range_sum(l, r)` | Sum the meters in `[l, r]` |

- **`NaiveArray`** (`baseline.py`) — scans the range: O(n) per update and query.
- **`SegmentTree`** (`segtree.py`) — lazy propagation: O(n) build, O(log n) per
  update and query.

The naive array is also the correctness oracle for the tests and benchmark.

## Screenshots

**Presentation deck** — problem, lazy-tag design, measured results, recommendation:

![Four-slide presentation preview](screenshots/slides-preview.png)

**Analytical report** — setup, workloads, and the measured numbers:

![First page of the analytical report](screenshots/report-preview.png)

**Benchmark charts** — log-log medians with min–max error bars; `X` marks the
adversarial `[1, n-2]` workload at n = 100,000:

| Update time | Query time |
| --- | --- |
| ![Update time vs n](update_runtime_vs_n.png) | ![Query time vs n](query_runtime_vs_n.png) |

![Peak memory vs n](memory_vs_n.png)

## Quick start

Requires Python 3.10+ (measured with CPython 3.15.2).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt

python -m pytest -q          # 39 passed
python benchmark.py          # full run, about 40 seconds
```

Useful flags: `--quick` (2 repeats), `--repeats 3`, `--no-plots`,
`--output-dir results`. A run writes `results.csv`, `system_info.txt`, and
three PNG graphs.

## Measured results

Median of five repeats on the machine in `system_info.txt` (Apple M4,
CPython 3.15.2). Full precision and min/max are in `results.csv`.

| Metric at n = 1,000,000 | NaiveArray | SegmentTree | Tree advantage |
| --- | ---: | ---: | ---: |
| Build | 1.381 ms | 110.599 ms | 80× slower |
| Update per op | 5.348 ms | 16.399 µs | 326× faster |
| Query per op | 3.463 ms | 11.742 µs | 295× faster |
| Peak memory | 46.19 MiB | 137.73 MiB | 2.98× more |

Small and adversarial inputs tell the other side of the story:

- At **n = 32** the naive array wins on every metric: build 1.292 µs vs
  8.084 µs, update 258.3 ns vs 1.508 µs, query 210.4 ns vs 726.7 ns.
- At **n = 1,000** the tree update is still slower (4.288 µs vs 3.647 µs), but
  the tree query is already faster (2.502 µs vs 3.401 µs).
- On the **adversarial `[1, n-2]` workload** (n = 100,000, alternating
  add/sum), the tree records 8.014 µs per update and 4.229 µs per query vs
  1.775 ms and 1.420 ms for the naive array — still about 221× and 336× ahead.
  It is faster than the random-range workload (10.913 µs / 5.777 µs) because
  the fixed range keeps fully covering the same interior nodes, so their lazy
  tags are combined and never pushed. The name describes the structural worst
  case by node count, not the measured time worst case.

## Benchmark workloads

| Workload | n | Per repeat | Repeats | Purpose |
| --- | ---: | --- | ---: | --- |
| `tiny_baseline_favored` | 32 | 100 updates + 100 queries | 5 | Baseline-favored case |
| `scaling` | 1,000–1,000,000 | 50 + 50 | 5 | Scaling series for the graphs |
| `large_n_many_ops` | 100,000 | 1,000 + 1,000 | 5 | High volume, random ranges |
| `tree_worst_case` | 100,000 | 1,000 + 1,000 | 5 | Adversarial `[1, n-2]`, alternating adds and sums |

Before timing, each workload runs 20 interleaved operations (10 adds + 10
queries), compares every tree query with `NaiveArray`, checks the final
whole-array sum, and calls `SegmentTree.validate()`.

`tree_worst_case` is timed one operation at a time so the adds and queries
genuinely alternate; the other workloads time a batch and divide by the
operation count.

## Design and correctness

The public API is **0-based and inclusive**; invalid ranges raise `ValueError`
before any mutation. Both implementations share `validation.validate_range`.

A segment-tree node stores the sum of its segment, plus an optional lazy tag:
a pending addition already included in that sum but not yet applied to the
children. A fully covered update adjusts the node and records the tag; a
partial update or query pushes the tag down first. Three invariants are
enforced in code and checked by `SegmentTree.validate()`:

1. `tree[node] == tree[left] + tree[right] + lazy[node] * segment_length`.
2. A push moves the tag without changing the parent sum.
3. `tree[node]` and `lazy[node]` always change together.

## Project layout

```text
.
├── baseline.py                 # NaiveArray, the O(n) oracle
├── segtree.py                  # Lazy SegmentTree
├── validation.py               # Shared range checks
├── benchmark.py                # Timing, memory, CSV, plots
├── tests/test_correctness.py   # 39 pytest cases
├── results.csv                 # Generated measurements
├── system_info.txt             # Machine and Python version
├── *_vs_n.png                  # Generated graphs
├── screenshots/                # README previews of the deck and report
└── deliverables/
    ├── ALGORITHM_DESIGN.docx
    ├── ANALYTICAL_REPORT.docx
    ├── PRESENTATION.pptx
    ├── VIVA_PREP.md
    └── data/                   # Copies of results.csv, system_info, graphs
```

## Deliverables

- **`deliverables/ALGORITHM_DESIGN.docx`** — contract, pseudocode, correctness
  argument, invariants, asymptotic analysis.
- **`deliverables/ANALYTICAL_REPORT.docx`** — setup, results, graphs,
  discussion, limitations, follow-up.
- **`deliverables/PRESENTATION.pptx`** — four-slide summary.
- **`deliverables/VIVA_PREP.md`** — spoken explanation, 22 viva questions,
  gotchas, function walkthrough, cheat sheet.

## Reproducibility

Every measured number in the docs comes from `results.csv` and
`system_info.txt`; the charts are the benchmark's own PNG outputs. Values are
medians of five repeats, with min/max recorded. Peak memory is
`tracemalloc`'s Python allocation peak, not process RSS. Results are specific
to this machine and interpreter, not universal constants.
