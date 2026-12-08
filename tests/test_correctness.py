"""Correctness tests for the naive array and the lazy segment tree.

The segment tree is always compared against ``NaiveArray`` (the oracle) and,
for fixed scenarios, against plain Python list arithmetic.
"""

from __future__ import annotations

import random

import pytest

from baseline import NaiveArray
from segtree import SegmentTree

IMPLEMENTATIONS = (NaiveArray, SegmentTree)


def assert_all_ranges_match(array, expected: list[int]) -> None:
    """Assert that every valid range sum in ``array`` matches ``expected``."""
    n = len(expected)
    for left in range(n):
        running = 0
        for right in range(left, n):
            running += expected[right]
            assert array.range_sum(left, right) == running, (
                f"range [{left}, {right}] does not match the oracle"
            )


@pytest.mark.parametrize("implementation", IMPLEMENTATIONS)
def test_queries_after_no_updates(implementation) -> None:
    """A fresh structure must return the original array's sums for all ranges."""
    values = [5, -3, 0, 8, 2]
    array = implementation(values)

    assert len(array) == len(values)
    assert array.range_sum(0, 4) == sum(values)
    assert_all_ranges_match(array, values)


@pytest.mark.parametrize("implementation", IMPLEMENTATIONS)
def test_single_element_ranges(implementation) -> None:
    """Single-element updates affect exactly one meter."""
    values = [10, 20, 30, 40]
    expected = list(values)
    array = implementation(values)

    for index, delta in enumerate([7, -2, 100, 0]):
        array.range_add(index, index, delta)
        expected[index] += delta
        assert array.range_sum(index, index) == expected[index]
        assert_all_ranges_match(array, expected)


@pytest.mark.parametrize("implementation", IMPLEMENTATIONS)
def test_full_range_updates(implementation) -> None:
    """Full-range updates must shift every element and the total."""
    values = [1, 2, 3, 4, 5]
    expected = list(values)
    array = implementation(values)

    for delta in (5, -12, 100, -3):
        array.range_add(0, len(values) - 1, delta)
        expected = [value + delta for value in expected]
        assert array.range_sum(0, len(values) - 1) == sum(expected)
        assert_all_ranges_match(array, expected)


@pytest.mark.parametrize("implementation", IMPLEMENTATIONS)
def test_overlapping_updates(implementation) -> None:
    """Overlapping updates must compose, including updates inside other ones."""
    values = [1, 2, 3, 4, 5, 6]
    expected = list(values)
    array = implementation(values)

    updates = [
        (1, 4, 10),
        (3, 5, -4),
        (0, 2, 7),
        (2, 2, -1),
        (2, 4, 3),
    ]
    for left, right, delta in updates:
        array.range_add(left, right, delta)
        for index in range(left, right + 1):
            expected[index] += delta
        assert_all_ranges_match(array, expected)

    if isinstance(array, SegmentTree):
        array.validate()


@pytest.mark.parametrize("implementation", IMPLEMENTATIONS)
def test_negative_increments(implementation) -> None:
    """Negative increments must work even when values become negative."""
    values = [-5, 0, 5, 10]
    expected = list(values)
    array = implementation(values)

    updates = [
        (0, 3, -7),
        (1, 2, -20),
        (2, 3, 4),
        (0, 0, -1),
    ]
    for left, right, delta in updates:
        array.range_add(left, right, delta)
        for index in range(left, right + 1):
            expected[index] += delta
        assert_all_ranges_match(array, expected)

    assert array.range_sum(0, 3) == sum(expected)


@pytest.mark.parametrize("implementation", IMPLEMENTATIONS)
def test_n_equals_one(implementation) -> None:
    """The smallest legal array must support repeated updates and queries."""
    array = implementation([42])

    assert len(array) == 1
    assert array.range_sum(0, 0) == 42

    array.range_add(0, 0, -50)
    assert array.range_sum(0, 0) == -8

    array.range_add(0, 0, 8)
    assert array.range_sum(0, 0) == 0

    assert_all_ranges_match(array, [0])

    if isinstance(array, SegmentTree):
        array.validate()


@pytest.mark.parametrize("implementation", IMPLEMENTATIONS)
@pytest.mark.parametrize(
    ("left", "right"),
    [
        (-1, 0),
        (0, 5),
        (5, 5),
        (3, 2),
        (2, 1),
        (-2, -1),
    ],
)
def test_invalid_ranges_raise_value_error(implementation, left, right) -> None:
    """Out-of-bounds or reversed ranges must raise ValueError and not mutate."""
    array = implementation([1, 2, 3, 4, 5])

    with pytest.raises(ValueError):
        array.range_sum(left, right)

    with pytest.raises(ValueError):
        array.range_add(left, right, 99)

    # Validation must happen before any mutation.
    assert array.range_sum(0, 4) == 15


@pytest.mark.parametrize("implementation", IMPLEMENTATIONS)
@pytest.mark.parametrize(("left", "right"), [(0.5, 2), (1, "2"), (None, 0)])
def test_non_integer_endpoints_raise_value_error(
    implementation, left, right
) -> None:
    """Every invalid range, including non-integer endpoints, raises ValueError."""
    array = implementation([1, 2, 3, 4, 5])

    with pytest.raises(ValueError):
        array.range_sum(left, right)

    with pytest.raises(ValueError):
        array.range_add(left, right, 1)


@pytest.mark.parametrize("implementation", IMPLEMENTATIONS)
def test_empty_input_is_rejected(implementation) -> None:
    """Both structures require at least one meter."""
    with pytest.raises(ValueError):
        implementation([])


def test_lazy_tags_do_not_corrupt_node_sums() -> None:
    """Invariant 1/3: full-cover tags and later partial updates stay consistent."""
    values = [3, 1, 4, 1, 5, 9, 2, 6]
    tree = SegmentTree(values)

    # Full-cover update leaves a pending tag on the root and higher nodes.
    tree.range_add(0, 7, 7)
    tree.validate()
    assert tree.range_sum(0, 7) == sum(values) + 7 * 8

    # A partial update forces the pending tags down the tree.
    tree.range_add(2, 5, -3)
    tree.validate()
    assert tree.range_sum(2, 5) == sum(values[2:6]) + 7 * 4 - 3 * 4

    # Queries also push tags; repeat them to make sure the result is stable.
    first = tree.range_sum(1, 6)
    second = tree.range_sum(1, 6)
    tree.validate()
    assert first == second == sum(values[1:7]) + 7 * 6 - 3 * 4

    # The root sum must equal the oracle for the whole array.
    assert tree.range_sum(0, 7) == sum(values) + 7 * 8 - 3 * 4


def test_boundary_range_alternating_adds_and_queries() -> None:
    """The adversarial ``[1, n-2]`` pattern must match the naive oracle.

    This is the pattern used by the ``tree_worst_case`` benchmark workload:
    the inner range splits at nearly every level, and every query immediately
    follows an update, so it also forces that update's tags down.
    """
    n = 64
    rng = random.Random(131)
    values = [rng.randint(-50, 50) for _ in range(n)]
    baseline = NaiveArray(values)
    tree = SegmentTree(values)

    for step in range(500):
        if step % 2 == 0:
            delta = rng.randint(-25, 25)
            baseline.range_add(1, n - 2, delta)
            tree.range_add(1, n - 2, delta)
            tree.validate()
        else:
            assert tree.range_sum(1, n - 2) == baseline.range_sum(1, n - 2)

    tree.validate()
    assert tree.range_sum(0, n - 1) == baseline.range_sum(0, n - 1)


@pytest.mark.parametrize("seed", [0, 1, 2, 3, 4])
def test_randomized_1000_interleaved_ops_against_baseline(seed: int) -> None:
    """1000 mixed operations must match the O(n) baseline on every query.

    This is the main differential test: the segment tree and the naive array
    receive the identical operation sequence, and every query result is
    compared.  The segment tree's structural invariants are also checked after
    every update.
    """
    rng = random.Random(seed)
    n = rng.randint(1, 64)
    values = [rng.randint(-50, 50) for _ in range(n)]

    baseline = NaiveArray(values)
    tree = SegmentTree(values)

    for step in range(1000):
        left = rng.randrange(n)
        right = rng.randrange(left, n)

        if rng.random() < 0.5:
            delta = rng.randint(-25, 25)
            baseline.range_add(left, right, delta)
            tree.range_add(left, right, delta)
            tree.validate()
        else:
            expected = baseline.range_sum(left, right)
            actual = tree.range_sum(left, right)
            assert actual == expected, (
                f"seed={seed} step={step} range=[{left}, {right}]: "
                f"segment tree {actual} != baseline {expected}"
            )

    # Final whole-array check and structural check.
    tree.validate()
    assert tree.range_sum(0, n - 1) == baseline.range_sum(0, n - 1)
