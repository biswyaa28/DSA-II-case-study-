"""A lazy-propagation segment tree for range add and range sum.

The tree is a standard recursive segment tree with one lazy tag per node.
It supports 0-based, inclusive ranges over a fixed non-empty array of integers.

Why lazy tags are pushed down or combined
-----------------------------------------
A node owns a contiguous segment and stores the sum of that whole segment.
When an update fully covers a node's segment, every element in it changes by
``delta``, so the node's sum can be adjusted immediately::

    tree[node] += delta * segment_length
    lazy[node] += delta

There is no need to visit the children.  ``lazy[node]`` records the part of
``tree[node]`` that the children do not know about yet.  This is the *combine*
case: consecutive full-cover updates simply add their tags together.

When a later update or query only *partially* covers that node, the children
must be brought up to date before descending into them.  The tag is therefore
*pushed down*: it is applied to both children (changing their sums and tags)
and then cleared from the parent.  Pushing preserves the parent sum, because
the tag was already included in it.

Correctness invariants
----------------------
1. Parent/child invariant: for every internal node,
   ``tree[node] == tree[left] + tree[right] + lazy[node] * segment_length``.
   In particular, immediately after a push-down ``lazy[node]`` is zero and
   ``tree[node] == tree[left] + tree[right]``.  This is asserted in ``_push``
   and re-checked for every node by ``validate()``.
2. Recomputation invariant: after a partial update, the parent is rebuilt from
   its two children (while its lazy tag is zero).  Tests additionally assert
   that every query result equals the naive baseline's result.
3. Lazy-tag invariant: ``_apply`` changes ``tree[node]`` and ``lazy[node]``
   together, so a node's own sum always includes its pending tag.  Pushing a
   tag never changes ``tree[node]``; it only copies the tag to the children.

All algorithm logic lives in this module; it performs no I/O.
"""

from __future__ import annotations

from collections.abc import Iterable

from validation import validate_range


class SegmentTree:
    """A range-add / range-sum segment tree with O(log n) operations.

    Args:
        values: Non-empty iterable of integers. The data is copied during
            construction.

    Attributes:
        n: Number of elements in the array.
    """

    __slots__ = ("n", "tree", "lazy")

    n: int
    tree: list[int]
    lazy: list[int]

    def __init__(self, values: Iterable[int]) -> None:
        """Build the tree in O(n) time from ``values``.

        Raises:
            ValueError: If ``values`` is empty.
        """
        data = list(values)
        if not data:
            raise ValueError("values must contain at least one element")
        self.n = len(data)
        # 4 * n is the standard safe upper bound for a recursive segment tree.
        self.tree = [0] * (4 * self.n)
        self.lazy = [0] * (4 * self.n)
        self._build(1, 0, self.n - 1, data)

    def __len__(self) -> int:
        """Return the number of elements in the underlying array."""
        return self.n

    # ------------------------------------------------------------------
    # Construction
    # ------------------------------------------------------------------
    def _build(self, node: int, lo: int, hi: int, values: list[int]) -> None:
        """Fill the subtree rooted at ``node`` from ``values[lo:hi + 1]``."""
        if lo == hi:
            self.tree[node] = values[lo]
            return
        mid = (lo + hi) // 2
        left = node * 2
        right = left + 1
        self._build(left, lo, mid, values)
        self._build(right, mid + 1, hi, values)
        self.tree[node] = self.tree[left] + self.tree[right]

    # ------------------------------------------------------------------
    # Lazy helpers
    # ------------------------------------------------------------------
    def _apply(self, node: int, lo: int, hi: int, delta: int) -> None:
        """Apply ``delta`` to a fully covered node without touching its children.

        Invariant 3: the node's sum and its lazy tag are updated together, so
        the pending tag is already reflected in ``tree[node]``.
        """
        self.tree[node] += delta * (hi - lo + 1)
        self.lazy[node] += delta

    def _push(self, node: int, lo: int, hi: int) -> None:
        """Push ``node``'s pending tag into its children, then clear it.

        This is required before descending into a partially covered node.
        Pushing does not change ``tree[node]``: the contribution was already
        counted when the tag was first applied.
        """
        tag = self.lazy[node]
        if tag == 0:
            return
        if lo != hi:
            mid = (lo + hi) // 2
            left = node * 2
            right = left + 1
            self._apply(left, lo, mid, tag)
            self._apply(right, mid + 1, hi, tag)

            # Invariant 1: after distributing the tag, the parent sum is
            # exactly the sum of its children (the parent tag is now zero).
            assert self.tree[node] == self.tree[left] + self.tree[right], (
                "lazy push-down broke the parent/child sum invariant"
            )
        self.lazy[node] = 0

    # ------------------------------------------------------------------
    # Public operations
    # ------------------------------------------------------------------
    def range_add(self, left: int, right: int, delta: int) -> None:
        """Add ``delta`` to every element in the inclusive range ``[left, right]``.

        Time complexity: O(log n) — at most O(log n) nodes are fully covered
        and O(log n) tags are pushed.

        Raises:
            ValueError: If the range is invalid.
        """
        validate_range(self.n, left, right)
        self._range_add(1, 0, self.n - 1, left, right, delta)

    def _range_add(
        self,
        node: int,
        lo: int,
        hi: int,
        ql: int,
        qr: int,
        delta: int,
    ) -> None:
        """Recursive worker for ``range_add`` on node segment ``[lo, hi]``."""
        if ql <= lo and hi <= qr:
            # Full cover: combine the update into this node's lazy tag.
            self._apply(node, lo, hi, delta)
            return

        # Partial cover: children need the parent's pending work first.
        self._push(node, lo, hi)
        mid = (lo + hi) // 2
        left = node * 2
        right = left + 1
        if ql <= mid:
            self._range_add(left, lo, mid, ql, qr, delta)
        if qr > mid:
            self._range_add(right, mid + 1, hi, ql, qr, delta)

        # Invariant 2: rebuild this node from its children. Its lazy tag is
        # zero here because _push cleared it above, so the general
        # parent/child invariant (Invariant 1) also holds.
        self.tree[node] = self.tree[left] + self.tree[right]
        assert self.tree[node] == (
            self.tree[left]
            + self.tree[right]
            + self.lazy[node] * (hi - lo + 1)
        ), "partial update broke the parent/child sum invariant"

    def range_sum(self, left: int, right: int) -> int:
        """Return the sum of elements in the inclusive range ``[left, right]``.

        Time complexity: O(log n). The query may push lazy tags down, which is
        safe because pushing preserves every node's sum.

        Raises:
            ValueError: If the range is invalid.
        """
        validate_range(self.n, left, right)
        return self._range_sum(1, 0, self.n - 1, left, right)

    def _range_sum(
        self,
        node: int,
        lo: int,
        hi: int,
        ql: int,
        qr: int,
    ) -> int:
        """Recursive worker for ``range_sum`` on node segment ``[lo, hi]``."""
        if ql <= lo and hi <= qr:
            return self.tree[node]

        self._push(node, lo, hi)
        mid = (lo + hi) // 2
        total = 0
        if ql <= mid:
            total += self._range_sum(node * 2, lo, mid, ql, qr)
        if qr > mid:
            total += self._range_sum(node * 2 + 1, mid + 1, hi, ql, qr)
        return total

    # ------------------------------------------------------------------
    # Diagnostics
    # ------------------------------------------------------------------
    def validate(self) -> None:
        """Assert the structural invariants for every node. Time: O(n).

        This is intended for tests and debugging, not for hot paths.  It
        verifies Invariant 1 for every internal node, including nodes that
        currently carry a pending lazy tag.

        Raises:
            AssertionError: If a node violates the parent/child sum invariant.
        """
        self._validate_node(1, 0, self.n - 1)

    def _validate_node(self, node: int, lo: int, hi: int) -> None:
        """Recursively check Invariant 1 for the subtree rooted at ``node``."""
        if lo == hi:
            return
        mid = (lo + hi) // 2
        left = node * 2
        right = left + 1
        self._validate_node(left, lo, mid)
        self._validate_node(right, mid + 1, hi)
        expected = (
            self.tree[left]
            + self.tree[right]
            + self.lazy[node] * (hi - lo + 1)
        )
        assert self.tree[node] == expected, (
            f"node {node} sum {self.tree[node]} != children {self.tree[left]} + "
            f"{self.tree[right]} + lazy {self.lazy[node]} * {hi - lo + 1}"
        )
