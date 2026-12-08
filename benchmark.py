"""Benchmark the naive array against the lazy segment tree.

For every array size the benchmark measures:

* construction time,
* per-update time (a batch of range adds),
* per-query time (a batch of range sums),
* peak traced memory during construction (``tracemalloc``).

Each measurement is repeated five times by default and summarized by its
median, minimum, and maximum.  Results are written to ``results.csv`` and
three graphs are generated with matplotlib.

The benchmark also runs an interleaved add/query sequence and compares every
segment-tree query with the naive baseline before recording the row.

Usage:
    python benchmark.py
    python benchmark.py --quick
    python benchmark.py --repeats 3 --output-dir results
"""

from __future__ import annotations

import argparse
import csv
import gc
import os
import platform
import random
import statistics
import subprocess
import sys
import time
import tracemalloc
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Sequence

import matplotlib

matplotlib.use("Agg")  # Headless-safe backend.
import matplotlib.pyplot as plt  # noqa: E402  (must follow matplotlib.use)

from baseline import NaiveArray
from segtree import SegmentTree

ArrayFactory = Callable[[Sequence[int]], object]


# ----------------------------------------------------------------------
# Configuration
# ----------------------------------------------------------------------
DEFAULT_NS = (1_000, 10_000, 100_000, 1_000_000)
DEFAULT_REPEATS = 5
DEFAULT_SCALING_OPS = 50
DEFAULT_STRESS_N = 100_000
DEFAULT_STRESS_OPS = 1_000
DEFAULT_TINY_N = 32
DEFAULT_TINY_OPS = 100
DEFAULT_CHECK_OPS = 20

VALUE_BOUND = 1_000_000
DELTA_BOUND = 1_000

IMPLEMENTATIONS: tuple[tuple[str, ArrayFactory], ...] = (
    ("NaiveArray", NaiveArray),
    ("SegmentTree", SegmentTree),
)


@dataclass(frozen=True)
class Workload:
    """A named benchmark scenario.

    ``pattern`` selects how the operations are generated:

    * ``"random"`` — mixed full-range, single-element, and random ranges;
    * ``"boundary"`` — every update and query uses ``[1, n - 2]``, the range
      that decomposes into the most segment-tree nodes, and adds and sums
      alternate during timing.
    """

    name: str
    n: int
    ops: int
    seed: int
    pattern: str = "random"


@dataclass(frozen=True)
class Summary:
    """Median/min/max of a list of samples."""

    median: float
    minimum: float
    maximum: float


@dataclass(frozen=True)
class Result:
    """One CSV row: one implementation on one workload."""

    workload: str
    n: int
    implementation: str
    ops: int
    repeats: int
    build: Summary
    update: Summary
    query: Summary
    memory: Summary


# ----------------------------------------------------------------------
# System information
# ----------------------------------------------------------------------
def _run_command(args: Sequence[str]) -> str | None:
    """Run a short system command and return stripped stdout, or None."""
    try:
        completed = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout.strip()


def _cpu_name() -> str:
    """Best-effort human-readable CPU model name."""
    if sys.platform == "darwin":
        value = _run_command(["sysctl", "-n", "machdep.cpu.brand_string"])
        if value:
            return value
    elif sys.platform.startswith("linux"):
        try:
            with open("/proc/cpuinfo", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("model name"):
                        return line.split(":", 1)[1].strip()
        except OSError:
            pass
    return platform.processor() or platform.machine() or "unknown"


def _ram_bytes() -> int | None:
    """Best-effort physical RAM size in bytes."""
    if sys.platform == "darwin":
        value = _run_command(["sysctl", "-n", "hw.memsize"])
        if value and value.isdigit():
            return int(value)
    elif sys.platform.startswith("linux"):
        try:
            with open("/proc/meminfo", encoding="utf-8") as handle:
                for line in handle:
                    if line.startswith("MemTotal:"):
                        return int(line.split()[1]) * 1024
        except (OSError, ValueError, IndexError):
            pass
    try:
        pages = os.sysconf("SC_PHYS_PAGES")
        page_size = os.sysconf("SC_PAGE_SIZE")
        if pages > 0 and page_size > 0:
            return int(pages * page_size)
    except (ValueError, OSError, AttributeError):
        pass
    return None


def human_bytes(value: float) -> str:
    """Format a byte count using binary units."""
    units = ("B", "KiB", "MiB", "GiB", "TiB")
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.2f} {unit}"
        value /= 1024
    return f"{value:.2f} TiB"


def collect_system_info() -> list[tuple[str, str]]:
    """Collect the environment information printed with the results."""
    ram = _ram_bytes()
    return [
        ("Platform", f"{platform.system()} {platform.release()} ({platform.machine()})"),
        ("CPU", _cpu_name()),
        ("Logical cores", str(os.cpu_count() or "unknown")),
        ("RAM", human_bytes(ram) if ram else "unknown"),
        (
            "Python",
            f"{platform.python_implementation()} {platform.python_version()} "
            f"({sys.executable})",
        ),
    ]


def print_system_info(info: list[tuple[str, str]]) -> None:
    """Print system information in a compact aligned block."""
    print("System information")
    print("------------------")
    width = max(len(label) for label, _ in info)
    for label, value in info:
        print(f"{label:<{width}} : {value}")
    print()


# ----------------------------------------------------------------------
# Workload construction
# ----------------------------------------------------------------------
def _random_range(rng: random.Random, n: int) -> tuple[int, int]:
    """Return a random non-empty inclusive range."""
    left = rng.randrange(n)
    right = rng.randrange(left, n)
    return left, right


def make_updates(n: int, count: int, rng: random.Random) -> list[tuple[int, int, int]]:
    """Generate ``count`` range-add operations, including edge-case ranges."""
    updates: list[tuple[int, int, int]] = []
    for index in range(count):
        if index % 17 == 0:
            left, right = 0, n - 1  # full-range update
        elif index % 11 == 0:
            left = right = rng.randrange(n)  # single-element update
        else:
            left, right = _random_range(rng, n)
        updates.append((left, right, rng.randint(-DELTA_BOUND, DELTA_BOUND)))
    return updates


def make_queries(n: int, count: int, rng: random.Random) -> list[tuple[int, int]]:
    """Generate ``count`` range-sum queries, including edge-case ranges."""
    queries: list[tuple[int, int]] = []
    for index in range(count):
        if index % 19 == 0:
            left, right = 0, n - 1  # full-range query
        elif index % 13 == 0:
            left = right = rng.randrange(n)  # single-element query
        else:
            left, right = _random_range(rng, n)
        queries.append((left, right))
    return queries


def make_check_ops(
    n: int,
    count: int,
    rng: random.Random,
) -> list[tuple[str, int, int, int]]:
    """Generate interleaved add/sum operations for differential checking."""
    ops: list[tuple[str, int, int, int]] = []
    for index in range(count):
        left, right = _random_range(rng, n)
        if index % 2 == 0:
            ops.append(("add", left, right, rng.randint(-DELTA_BOUND, DELTA_BOUND)))
        else:
            ops.append(("sum", left, right, 0))
    return ops


def make_boundary_updates(
    n: int,
    count: int,
    rng: random.Random,
) -> list[tuple[int, int, int]]:
    """Generate updates on ``[1, n - 2]``, the segment tree's slowest range.

    The inner range misses both ends, so a query or update splits at almost
    every level and visits close to the maximum number of nodes.
    """
    if n < 3:
        raise ValueError("boundary workload needs at least three elements")
    return [
        (1, n - 2, rng.randint(-DELTA_BOUND, DELTA_BOUND)) for _ in range(count)
    ]


def make_boundary_queries(n: int, count: int) -> list[tuple[int, int]]:
    """Return ``count`` copies of ``[1, n - 2]`` for the adversarial workload."""
    if n < 3:
        raise ValueError("boundary workload needs at least three elements")
    return [(1, n - 2) for _ in range(count)]


def make_boundary_check_ops(
    n: int,
    count: int,
    rng: random.Random,
) -> list[tuple[str, int, int, int]]:
    """Alternate boundary adds and sums for differential checking."""
    ops: list[tuple[str, int, int, int]] = []
    for index in range(count):
        if index % 2 == 0:
            ops.append(("add", 1, n - 2, rng.randint(-DELTA_BOUND, DELTA_BOUND)))
        else:
            ops.append(("sum", 1, n - 2, 0))
    return ops


def build_workloads(
    ns: Sequence[int],
    scaling_ops: int,
    stress_n: int,
    stress_ops: int,
    tiny_n: int,
    tiny_ops: int,
) -> list[Workload]:
    """Create the workload families used by the benchmark."""
    workloads: list[Workload] = [
        Workload("tiny_baseline_favored", tiny_n, tiny_ops, seed=7),
    ]
    workloads.extend(
        Workload("scaling", n, scaling_ops, seed=1_000 + n) for n in ns
    )
    workloads.append(Workload("large_n_many_ops", stress_n, stress_ops, seed=99))
    workloads.append(
        Workload(
            "tree_worst_case",
            stress_n,
            stress_ops,
            seed=131,
            pattern="boundary",
        )
    )
    return workloads


# ----------------------------------------------------------------------
# Measurement helpers
# ----------------------------------------------------------------------
def summarize(samples: Sequence[float]) -> Summary:
    """Return median/min/max for a non-empty sample list."""
    if not samples:
        raise ValueError("cannot summarize an empty sample list")
    return Summary(
        median=statistics.median(samples),
        minimum=min(samples),
        maximum=max(samples),
    )


def timed(function: Callable[[], object]) -> tuple[float, object]:
    """Run ``function`` with the cyclic GC paused and return (seconds, result).

    Reference counting still reclaims temporary integers immediately; pausing
    the cyclic collector only removes avoidable pauses from the measurement.
    """
    gc.collect()
    was_enabled = gc.isenabled()
    gc.disable()
    try:
        start = time.perf_counter()
        result = function()
        elapsed = time.perf_counter() - start
    finally:
        if was_enabled:
            gc.enable()
    return elapsed, result


def measure_peak_memory(factory: ArrayFactory, n: int, seed: int) -> int:
    """Measure peak traced memory for generating an array and constructing it.

    The input values are allocated inside the traced region so the number
    includes the array's actual storage, not just auxiliary tree nodes.  The
    value is the ``tracemalloc`` peak in bytes.
    """
    gc.collect()
    tracemalloc.start()
    try:
        rng = random.Random(seed)
        values = [rng.randint(-VALUE_BOUND, VALUE_BOUND) for _ in range(n)]
        structure = factory(values)
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    del structure
    del values
    return int(peak)


def measure_times(
    factory: ArrayFactory,
    values: Sequence[int],
    updates: Sequence[tuple[int, int, int]],
    queries: Sequence[tuple[int, int]],
    repeats: int,
) -> tuple[Summary, Summary, Summary]:
    """Repeat build/update/query measurements and return their summaries."""
    build_samples: list[float] = []
    update_samples: list[float] = []
    query_samples: list[float] = []

    for _ in range(repeats):
        build_seconds, structure = timed(lambda: factory(values))
        build_samples.append(build_seconds)

        def run_updates(structure=structure) -> None:
            for left, right, delta in updates:
                structure.range_add(left, right, delta)

        update_seconds, _ = timed(run_updates)
        update_samples.append(update_seconds / len(updates))

        def run_queries(structure=structure) -> None:
            for left, right in queries:
                structure.range_sum(left, right)

        query_seconds, _ = timed(run_queries)
        query_samples.append(query_seconds / len(queries))

        del structure

    return (
        summarize(build_samples),
        summarize(update_samples),
        summarize(query_samples),
    )


def measure_interleaved_times(
    factory: ArrayFactory,
    values: Sequence[int],
    updates: Sequence[tuple[int, int, int]],
    queries: Sequence[tuple[int, int]],
    repeats: int,
) -> tuple[Summary, Summary, Summary]:
    """Time alternating add/sum operations, one operation at a time.

    This is used for the adversarial workload, where the add and the query
    interleave and each query inherits the lazy tags left by the previous add.
    Each operation is wrapped in its own ``perf_counter`` call; that fixed
    timer cost (well below a microsecond) is included in both implementations'
    times.
    """
    build_samples: list[float] = []
    update_samples: list[float] = []
    query_samples: list[float] = []

    for _ in range(repeats):
        build_seconds, structure = timed(lambda: factory(values))
        build_samples.append(build_seconds)

        gc.collect()
        was_enabled = gc.isenabled()
        gc.disable()
        update_total = 0.0
        query_total = 0.0
        try:
            for (left, right, delta), (qleft, qright) in zip(updates, queries):
                start = time.perf_counter()
                structure.range_add(left, right, delta)
                update_total += time.perf_counter() - start

                start = time.perf_counter()
                structure.range_sum(qleft, qright)
                query_total += time.perf_counter() - start
        finally:
            if was_enabled:
                gc.enable()

        update_samples.append(update_total / len(updates))
        query_samples.append(query_total / len(queries))
        del structure

    return (
        summarize(build_samples),
        summarize(update_samples),
        summarize(query_samples),
    )


# ----------------------------------------------------------------------
# Correctness
# ----------------------------------------------------------------------
def verify_interleaved(
    values: Sequence[int],
    ops: Sequence[tuple[str, int, int, int]],
) -> int:
    """Run the same interleaved workload on both implementations.

    Every segment-tree query is compared with the naive oracle.  At the end
    the tree's structural invariants are validated and whole-array sums are
    compared.

    Returns:
        Number of query results that were checked.

    Raises:
        AssertionError: If any result differs from the baseline.
    """
    baseline = NaiveArray(values)
    tree = SegmentTree(values)
    checked = 0

    for step, (kind, left, right, value) in enumerate(ops):
        if kind == "add":
            baseline.range_add(left, right, value)
            tree.range_add(left, right, value)
        else:
            expected = baseline.range_sum(left, right)
            actual = tree.range_sum(left, right)
            if actual != expected:
                raise AssertionError(
                    f"step {step}, range [{left}, {right}]: "
                    f"segment tree {actual} != baseline {expected}"
                )
            checked += 1

    tree.validate()
    n = len(values)
    final_expected = baseline.range_sum(0, n - 1)
    final_actual = tree.range_sum(0, n - 1)
    if final_actual != final_expected:
        raise AssertionError(
            f"final full-range sum: segment tree {final_actual} "
            f"!= baseline {final_expected}"
        )
    return checked


# ----------------------------------------------------------------------
# Main benchmark loop
# ----------------------------------------------------------------------
def benchmark_workload(
    workload: Workload,
    repeats: int,
    check_ops: int,
) -> list[Result]:
    """Benchmark both implementations on one workload."""
    rng = random.Random(workload.seed)
    values = [rng.randint(-VALUE_BOUND, VALUE_BOUND) for _ in range(workload.n)]
    if workload.pattern == "boundary":
        updates = make_boundary_updates(workload.n, workload.ops, rng)
        queries = make_boundary_queries(workload.n, workload.ops)
        checks = make_boundary_check_ops(
            workload.n, check_ops, random.Random(workload.seed + 1)
        )
    else:
        updates = make_updates(workload.n, workload.ops, rng)
        queries = make_queries(workload.n, workload.ops, rng)
        checks = make_check_ops(
            workload.n, check_ops, random.Random(workload.seed + 1)
        )

    print(
        f"[{workload.name}] n={workload.n:,}, "
        f"{workload.ops} updates + {workload.ops} queries per repeat"
    )

    checked = verify_interleaved(values, checks)
    print(f"  correctness: {checked} interleaved queries matched the baseline")
    if workload.pattern == "boundary":
        print("  timing: alternating add/sum on [1, n-2], one operation at a time")

    results: list[Result] = []
    for name, factory in IMPLEMENTATIONS:
        if workload.pattern == "boundary":
            build, update, query = measure_interleaved_times(
                factory, values, updates, queries, repeats
            )
        else:
            build, update, query = measure_times(
                factory, values, updates, queries, repeats
            )
        memory = summarize(
            [
                float(measure_peak_memory(factory, workload.n, workload.seed))
                for _ in range(repeats)
            ]
        )
        results.append(
            Result(
                workload=workload.name,
                n=workload.n,
                implementation=name,
                ops=workload.ops,
                repeats=repeats,
                build=build,
                update=update,
                query=query,
                memory=memory,
            )
        )
        print(
            f"  {name:<12} build={format_seconds(build.median):>10}  "
            f"update={format_seconds(update.median) + '/op':>12}  "
            f"query={format_seconds(query.median) + '/op':>12}  "
            f"peak={human_bytes(memory.median):>10}"
        )
    print()
    return results


# ----------------------------------------------------------------------
# Output: console, CSV, plots
# ----------------------------------------------------------------------
def format_seconds(value: float) -> str:
    """Format a duration with an adaptive unit."""
    if value >= 1.0:
        return f"{value:.3f} s"
    if value >= 1e-3:
        return f"{value * 1e3:.3f} ms"
    if value >= 1e-6:
        return f"{value * 1e6:.3f} us"
    return f"{value * 1e9:.1f} ns"


def print_summary_table(results: Sequence[Result]) -> None:
    """Print a compact plain-text version of the CSV data."""
    print("Summary (median of repeated trials)")
    print("-" * 104)
    print(
        f"{'workload':<24}{'n':>10}  {'implementation':<14}"
        f"{'build':>11}{'update/op':>13}{'query/op':>13}{'peak memory':>14}"
    )
    for result in results:
        print(
            f"{result.workload:<24}{result.n:>10,}  "
            f"{result.implementation:<14}"
            f"{format_seconds(result.build.median):>11}"
            f"{format_seconds(result.update.median):>13}"
            f"{format_seconds(result.query.median):>13}"
            f"{human_bytes(result.memory.median):>14}"
        )
    print()


def write_csv(results: Sequence[Result], path: Path) -> None:
    """Write all summaries to a wide-format CSV file."""
    fieldnames = [
        "workload",
        "n",
        "implementation",
        "ops_per_repeat",
        "repeats",
        "build_median_s",
        "build_min_s",
        "build_max_s",
        "update_median_s_per_op",
        "update_min_s_per_op",
        "update_max_s_per_op",
        "query_median_s_per_op",
        "query_min_s_per_op",
        "query_max_s_per_op",
        "peak_memory_median_bytes",
        "peak_memory_min_bytes",
        "peak_memory_max_bytes",
    ]
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for result in results:
            writer.writerow(
                {
                    "workload": result.workload,
                    "n": result.n,
                    "implementation": result.implementation,
                    "ops_per_repeat": result.ops,
                    "repeats": result.repeats,
                    "build_median_s": f"{result.build.median:.12g}",
                    "build_min_s": f"{result.build.minimum:.12g}",
                    "build_max_s": f"{result.build.maximum:.12g}",
                    "update_median_s_per_op": f"{result.update.median:.12g}",
                    "update_min_s_per_op": f"{result.update.minimum:.12g}",
                    "update_max_s_per_op": f"{result.update.maximum:.12g}",
                    "query_median_s_per_op": f"{result.query.median:.12g}",
                    "query_min_s_per_op": f"{result.query.minimum:.12g}",
                    "query_max_s_per_op": f"{result.query.maximum:.12g}",
                    "peak_memory_median_bytes": f"{result.memory.median:.0f}",
                    "peak_memory_min_bytes": f"{result.memory.minimum:.0f}",
                    "peak_memory_max_bytes": f"{result.memory.maximum:.0f}",
                }
            )


def _plot_runtime(
    results: Sequence[Result],
    attribute: str,
    ylabel: str,
    title: str,
    path: Path,
) -> None:
    """Plot median runtime vs n on log-log axes, with min/max error bars."""
    figure, axis = plt.subplots(figsize=(8.0, 5.0))
    colors = {"NaiveArray": "#d62728", "SegmentTree": "#1f77b4"}

    for name, _ in IMPLEMENTATIONS:
        rows = sorted(
            (
                result
                for result in results
                if result.workload == "scaling" and result.implementation == name
            ),
            key=lambda result: result.n,
        )
        if not rows:
            continue
        summary = [getattr(result, attribute) for result in rows]
        medians = [item.median for item in summary]
        lower = [item.median - item.minimum for item in summary]
        upper = [item.maximum - item.median for item in summary]
        axis.errorbar(
            [result.n for result in rows],
            medians,
            yerr=[lower, upper],
            marker="o",
            markersize=6,
            capsize=3,
            linewidth=2,
            color=colors[name],
            label=name,
        )

        adversarial = [
            result
            for result in results
            if result.workload == "tree_worst_case"
            and result.implementation == name
        ]
        if adversarial:
            point = adversarial[0]
            point_summary = getattr(point, attribute)
            axis.scatter(
                [point.n],
                [point_summary.median],
                marker="X",
                s=80,
                color=colors[name],
                edgecolors="black",
                linewidths=0.5,
                zorder=5,
                label=f"{name} on [1, n-2]",
            )

    axis.set_xscale("log")
    axis.set_yscale("log")
    axis.set_xlabel("Array size n (elements)")
    axis.set_ylabel(ylabel)
    axis.set_title(title)
    axis.grid(True, which="both", alpha=0.25)
    axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=160)
    plt.close(figure)


def _plot_memory(results: Sequence[Result], path: Path) -> None:
    """Plot median peak traced memory vs n on log-log axes."""
    figure, axis = plt.subplots(figsize=(8.0, 5.0))
    colors = {"NaiveArray": "#d62728", "SegmentTree": "#1f77b4"}

    for name, _ in IMPLEMENTATIONS:
        rows = sorted(
            (
                result
                for result in results
                if result.workload == "scaling" and result.implementation == name
            ),
            key=lambda result: result.n,
        )
        if not rows:
            continue
        summary = [result.memory for result in rows]
        medians = [item.median / (1024 * 1024) for item in summary]
        lower = [(item.median - item.minimum) / (1024 * 1024) for item in summary]
        upper = [(item.maximum - item.median) / (1024 * 1024) for item in summary]
        axis.errorbar(
            [result.n for result in rows],
            medians,
            yerr=[lower, upper],
            marker="o",
            markersize=6,
            capsize=3,
            linewidth=2,
            color=colors[name],
            label=name,
        )

    axis.set_xscale("log")
    axis.set_yscale("log")
    axis.set_xlabel("Array size n (elements)")
    axis.set_ylabel("Peak traced memory (MiB)")
    axis.set_title("Peak memory during construction vs array size")
    axis.grid(True, which="both", alpha=0.25)
    axis.legend()
    figure.tight_layout()
    figure.savefig(path, dpi=160)
    plt.close(figure)


def make_plots(results: Sequence[Result], output_dir: Path) -> list[Path]:
    """Generate the three requested graphs and return their paths."""
    update_path = output_dir / "update_runtime_vs_n.png"
    query_path = output_dir / "query_runtime_vs_n.png"
    memory_path = output_dir / "memory_vs_n.png"

    _plot_runtime(
        results,
        attribute="update",
        ylabel="Median time per update (seconds, log scale)",
        title="Range update: runtime vs array size",
        path=update_path,
    )
    _plot_runtime(
        results,
        attribute="query",
        ylabel="Median time per query (seconds, log scale)",
        title="Range sum: runtime vs array size",
        path=query_path,
    )
    _plot_memory(results, memory_path)
    return [update_path, query_path, memory_path]


# ----------------------------------------------------------------------
# CLI
# ----------------------------------------------------------------------
def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse command-line options."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--quick",
        action="store_true",
        help="smaller sizes/operation counts for a fast smoke run",
    )
    parser.add_argument(
        "--repeats",
        type=int,
        default=None,
        help=f"trials per measurement (default: {DEFAULT_REPEATS}, quick: 2)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent,
        help="directory for results.csv and graph files (default: project root)",
    )
    parser.add_argument(
        "--no-plots",
        action="store_true",
        help="skip matplotlib graph generation",
    )
    return parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    """Run the benchmark and write CSV, graphs, and system information."""
    args = parse_args(argv)
    if args.repeats is not None and args.repeats < 1:
        raise SystemExit("--repeats must be at least 1")

    repeats = args.repeats if args.repeats is not None else (2 if args.quick else 5)
    if args.quick:
        ns = (1_000, 10_000, 100_000)
        scaling_ops = 20
        stress_n = 20_000
        stress_ops = 100
        tiny_ops = 50
        check_ops = 10
    else:
        ns = DEFAULT_NS
        scaling_ops = DEFAULT_SCALING_OPS
        stress_n = DEFAULT_STRESS_N
        stress_ops = DEFAULT_STRESS_OPS
        tiny_ops = DEFAULT_TINY_OPS
        check_ops = DEFAULT_CHECK_OPS

    output_dir = args.output_dir.expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)

    info = collect_system_info()
    print_system_info(info)
    (output_dir / "system_info.txt").write_text(
        "\n".join(f"{label}: {value}" for label, value in info) + "\n",
        encoding="utf-8",
    )

    workloads = build_workloads(
        ns=ns,
        scaling_ops=scaling_ops,
        stress_n=stress_n,
        stress_ops=stress_ops,
        tiny_n=DEFAULT_TINY_N,
        tiny_ops=tiny_ops,
    )

    print(
        f"Repeats per measurement: {repeats}; "
        f"interleaved correctness checks per workload: {check_ops}\n"
    )

    results: list[Result] = []
    started = time.perf_counter()
    for workload in workloads:
        results.extend(benchmark_workload(workload, repeats, check_ops))
    elapsed = time.perf_counter() - started

    csv_path = output_dir / "results.csv"
    write_csv(results, csv_path)
    print_summary_table(results)

    plot_paths: list[Path] = []
    if not args.no_plots:
        plot_paths = make_plots(results, output_dir)

    print(f"Benchmark finished in {elapsed:.1f} s")
    print(f"CSV    : {csv_path}")
    for path in plot_paths:
        print(f"Graph  : {path}")
    print(f"System : {output_dir / 'system_info.txt'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
