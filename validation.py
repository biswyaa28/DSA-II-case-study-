"""Shared range validation for the meter-array implementations.

Both the naive baseline and the lazy segment tree accept 0-based, inclusive
ranges.  Keeping validation in one place guarantees that the two
implementations reject exactly the same inputs.
"""

from __future__ import annotations


def validate_range(n: int, left: int, right: int) -> None:
    """Validate a 0-based inclusive range ``[left, right]`` for length ``n``.

    Args:
        n: Number of elements in the array. Must be positive.
        left: First index of the range (inclusive).
        right: Last index of the range (inclusive).

    Raises:
        ValueError: If ``left`` or ``right`` is not an integer, ``n`` is not
            positive, an index is outside ``[0, n - 1]``, or ``left > right``.
    """
    if not isinstance(left, int) or not isinstance(right, int):
        raise ValueError("range endpoints must be integers")
    if n <= 0:
        raise ValueError("the array must contain at least one element")
    if left < 0 or right >= n:
        raise ValueError(
            f"range [{left}, {right}] is outside the valid range [0, {n - 1}]"
        )
    if left > right:
        raise ValueError(f"range start {left} must not exceed range end {right}")
