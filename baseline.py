"""Naive reference implementation of a range-add / range-sum array.

``NaiveArray`` is deliberately simple: every update and every query walks the
requested range element by element.  It is O(n) per operation and exists for
two reasons:

* it is easy to verify by inspection, and
* it is the correctness oracle used by the tests and the benchmark.
"""

from __future__ import annotations

from collections.abc import Iterable

from validation import validate_range


class NaiveArray:
    """A range-add / range-sum array with O(n) updates and queries.

    The array stores Python integers and uses 0-based, inclusive ranges.
    All algorithm logic lives here; this module performs no I/O.
    """

    __slots__ = ("_values",)

    def __init__(self, values: Iterable[int]) -> None:
        """Create a naive array from ``values``.

        Args:
            values: Non-empty iterable of integers. The data is copied so the
                caller cannot mutate the internal array by accident.

        Raises:
            ValueError: If ``values`` is empty.
        """
        data = list(values)
        if not data:
            raise ValueError("values must contain at least one element")
        self._values = data

    def __len__(self) -> int:
        """Return the number of meters in the array."""
        return len(self._values)

    def range_add(self, left: int, right: int, delta: int) -> None:
        """Add ``delta`` to every element in the inclusive range ``[left, right]``.

        Time complexity: O(right - left + 1), i.e. O(n) in the worst case.

        Raises:
            ValueError: If the range is invalid.
        """
        validate_range(len(self._values), left, right)
        values = self._values
        for index in range(left, right + 1):
            values[index] += delta

    def range_sum(self, left: int, right: int) -> int:
        """Return the sum of elements in the inclusive range ``[left, right]``.

        Time complexity: O(right - left + 1), i.e. O(n) in the worst case.

        Raises:
            ValueError: If the range is invalid.
        """
        validate_range(len(self._values), left, right)
        total = 0
        values = self._values
        for index in range(left, right + 1):
            total += values[index]
        return total
