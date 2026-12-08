# Viva Prep — Case Study 131

**How to use this sheet**

- Section 1 is a spoken script. Read it aloud twice; it is written the way you would actually say it.
- Sections 2 and 3 are question-and-answer practice. Learn the first sentence of each answer first, then add detail.
- Section 4 is for a whiteboard or “explain your code” question.
- Section 5 is the last-minute cheat sheet. If you remember only one page, remember that one.

All measured numbers below come from `deliverables/data/results.csv` (full run, median of five repeats) and `system_info.txt`. The hand-worked example in Section 4 is arithmetic on a small array, not a benchmark result.

---

## 1. Two-minute plain-English explanation

> **Say this at a calm pace. It is about 325 words, which is roughly two minutes at a steady pace.**

Okay, so my project is about a row of utility meters: an array of integer readings. I need two operations: add a number to every meter in a range, and ask for the sum of a range. Ranges are zero-based and inclusive, so `range_sum(0, n-1)` means the whole array.

The simple version, `NaiveArray` in `baseline.py`, loops over the range; a full-range operation is O(n).

The faster version, `SegmentTree` in `segtree.py`, stores the array as a binary tree. Each node keeps the sum of a segment, so a query combines a few stored sums in O(log n).

The hard part is updates. If an update fully covers a node, I do not walk every element. I add delta times the segment length to the node's sum and store delta in a lazy tag; the children are left alone. Later, if an operation only partly covers that node, I push the tag down: add it to both children, check the parent still equals their sum, and clear the parent tag. Pushing does not change the parent sum, because the parent already included the tag. A later full-cover update simply combines into the same tag.

For correctness, I compare the tree with the naive array. There are 39 pytest tests: fixed cases, an adversarial `[1, n-2]` test, and five randomized runs of 1,000 operations. `SegmentTree.validate()` also checks the parent-child sum invariant.

`benchmark.py` runs both on the same inputs, repeats five times, and reports the median. At n = 1,000,000, the tree's update is 16.399 microseconds and its query is 11.742 microseconds; the naive array is 5.348 milliseconds and 3.463 milliseconds. The trade-off is build time — 110.599 milliseconds versus 1.381 milliseconds — and peak memory — 137.73 MiB versus 46.19 MiB, about three times. At n = 32, the naive array wins: its update is 258.3 nanoseconds versus 1.508 microseconds. So the conclusion is not “the tree is always better”; it is “choose by workload and size”.

---

## 2. Twenty-two likely viva questions

### Basics and contract

**Q1. What is the project in one sentence?**
It implements and compares two ways to support `range_add(l, r, delta)` and `range_sum(l, r)` on an integer array: `NaiveArray`, which scans the range, and `SegmentTree`, which uses lazy propagation to get O(log n) updates and queries.

**Q2. Why do you need lazy propagation?**
Because a range update can cover a huge segment. Visiting every element would be O(n). A lazy tag lets me change one node's sum and remember the pending change for its children; I only pay when someone actually needs those children.

**Q3. What does a lazy tag actually mean?**
`lazy[node]` is an addition that is already included in `tree[node]` but not yet applied to the node's children. It is a promise: “every element in this segment still needs this delta added below.”

**Q4. When do you combine a tag, and when do you push it down?**
Full cover → combine: `tree[node] += delta * segment_length` and `lazy[node] += delta`, then return without visiting children. Partial cover → `_push` first: copy the parent tag to both children, clear the parent, then recurse only into the overlapping children. A query also pushes on a partial cover because it needs correct child sums.

**Q5. Walk through `_push`. Why doesn't the parent sum change?**
`_push` reads `tag = lazy[node]`. If it is zero, return. If the node is not a leaf, it calls `_apply` on both children with that tag, asserts `tree[node] == tree[left] + tree[right]`, then sets `lazy[node] = 0`. Before the push, `tree[node]` already included `tag * length`; after the push, the children include it, so the total is unchanged. For a leaf, `_push` just clears the tag; there are no children and the leaf sum is already correct.

**Q6. Why is the segment tree faster at large n?**
Each operation touches O(log n) tree nodes, not k array elements. At n = 1,000,000 the measured median update is 16.399 µs versus 5.348 ms for the naive array, and the median query is 11.742 µs versus 3.463 ms.

**Q7. Why does the naive baseline win on tiny n?**
At n = 32 the tree's constant costs dominate: recursion, function calls, two `4n` lists, and lazy bookkeeping. Measured medians at n = 32: naive build 1.292 µs, update 258.3 ns, query 210.4 ns; tree build 8.084 µs, update 1.508 µs, query 726.7 ns.

**Q8. Why does the segment tree use about three times the memory?**
It keeps `tree` and `lazy`, two lists of `4n` slots, while the naive array keeps one list of n slots. `4n` is a safe upper bound for a recursive tree. Measured peak memory at n = 1,000,000: 137.73 MiB for the tree versus 46.19 MiB for the naive array, a ratio of 2.98×. It is not 8× because Python lists hold references, many slots are zero or shared small integers, and `tracemalloc` measures Python allocations during input generation plus construction, not process RSS.

**Q9. How are negative increments handled?**
`delta` is an ordinary Python integer. `_apply` does `tree[node] += delta * segment_length` and `lazy[node] += delta`; a negative delta follows exactly the same path. `test_negative_increments` uses −7, −20, +4, and −1, and the values become negative. Python integers are arbitrary precision, so there is no overflow special case.

**Q10. Are ranges zero-based or one-based? Inclusive or exclusive?**
The public API is zero-based and inclusive: `[l, r]` includes both ends. `validate_range(n, l, r)` requires `0 <= l <= r < n`. For n = 5, `range_sum(0, 4)` is the whole array and `range_sum(0, 5)` raises `ValueError`. Tree nodes are numbered from 1 internally, but users never see that.

**Q11. What happens if the range is invalid?**
`validate_range` raises `ValueError` for non-integer endpoints, out-of-bounds indices, reversed ranges, and `n <= 0`; the constructors also reject empty input. The public methods validate before any mutation, so a rejected update leaves the array unchanged. The tests check that.

### Cost and implementation

**Q12. What is the cost of build versus update versus query?**
Naive: build O(n) to copy the values; update and query are O(k), where k is the range length, and O(n) for a full range. Tree: build O(n); update and query are O(log n) in the worst case; a full-cover update is O(1). Both use O(n) memory, but the tree also has an O(log n) recursion stack.

**Q13. Why do you use `4n` slots and put the root at node 1?**
A recursive tree with midpoint splitting can need almost `4n` slots in the worst case, so `4n` is a simple safe bound. Numbering the root 1 makes the children `2*node` and `2*node+1`, so slot 0 is unused. That is an internal detail; the array API is still zero-based.

**Q14. What is the difference between `tree[node]` and `lazy[node]`?**
`tree[node]` is the real sum of the segment, including any pending tag. `lazy[node]` is the part of that sum that the children do not know about yet. Invariant 1 connects them: `tree[node] == tree[left] + tree[right] + lazy[node] * segment_length`.

**Q15. What does `SegmentTree.validate()` check?**
It is an O(n) debugging check. It walks every internal node and asserts `tree[node] == tree[left] + tree[right] + lazy[node] * segment_length`. The tests call it after updates, and the benchmark calls it before timing. It checks the representation, not performance.

**Q16. What do the tests prove, and what do they not prove?**
They prove that on the tested inputs the tree matches the naive oracle for every query and that `validate()` passes. The fixed tests also assert hand-computed values. They do not prove correctness for every possible sequence — the design document gives the induction argument — and they do not prove performance, thread safety, or memory behavior. The randomized tests are five seeds, n from 1 to 64, 1,000 interleaved operations per seed; a separate test runs 500 alternating adds and queries on `[1, n-2]`; the benchmark adds a 20-operation check for every workload.

### Measurement

**Q17. How does Python overhead affect your timings?**
Both structures are pure Python. The naive array pays per element in an interpreted loop; the tree pays recursion, function calls, list indexing, lazy pushes, and integer allocation. That is why constants dominate at small n and why the asymptotic win appears only after n grows. All timings are on CPython 3.15.2 on an Apple M4; absolute numbers will differ on another machine.

**Q18. Why did you use the median of repeated runs?**
Timing is noisy because of OS scheduling, cache state, and CPU frequency. I used five repeats; the median is robust to one unusually slow or fast run. `results.csv` also stores the minimum and maximum so the spread is visible. I did not compute confidence intervals or significance tests, and the report says so.

**Q19. How did you run the benchmark?**
`benchmark.py` builds both structures on identical values, times a batch of updates and a batch of queries, divides by the operation count, repeats five times, and takes the median. The `tree_worst_case` workload is timed differently: its adds and sums alternate on `[1, n-2]`, and each operation gets its own `perf_counter` call. Before timing it runs 20 interleaved operations (10 additions and 10 queries), compares every query with `NaiveArray`, compares the final whole-array sum, and calls `SegmentTree.validate()`. Peak memory is `tracemalloc` during input generation and construction; the cyclic GC is paused only during timed regions.

**Q20. What is the main limitation, and what would you do next?**
This is one Python implementation on one Apple M4 system with CPython 3.15.2, five repeats, and median/min/max summaries only. There are no confidence intervals, the ranges are synthetic, peak memory is `tracemalloc` rather than process RSS, and I did not measure an amortized session-level break-even. A follow-up would measure total session time including construction for realistic update/query mixes and range lengths around n = 1,000 to n = 10,000, and compare process RSS and another Python runtime.

**Q21. What input stresses your segment tree?**
The structural worst case is a range that is neither a full cover nor a single element, such as `[1, n-2]`. At almost every level it partially covers the boundary nodes, so it splits into close to the maximum number of nodes. I benchmark it at n = 100,000 with 1,000 updates and 1,000 queries, alternating the two, so each query also sees the tags left by the previous update. Measured medians: tree 8.014 µs per update and 4.229 µs per query, versus 1.775 ms and 1.420 ms for the naive array. The surprise is that this is faster than the random-range workload (10.913 µs update, 5.777 µs query): the fixed range keeps hitting the same interior nodes that it always fully covers, so their tags are combined and never pushed. The node count is the structural worst case; it is not the measured time worst case.

**Q22. Why is update slower than query, even for the tree?**
Measured: the median update time exceeds the median query time in every row of `results.csv`. At n = 1,000,000 the naive update is 5.348 ms against a 3.463 ms query, and the tree update is 16.399 µs against an 11.742 µs query. Explanation: the naive update is a read-modify-write loop (`A[i] = A[i] + delta`), while the query only accumulates a running total. The tree update pushes tags, recurses, and recomputes each visited parent's sum on the way back up, with an invariant assertion; the query pushes and adds the returned child sums but does not rewrite parent sums. The ordering is measured; the mechanism is an explanation.

---

## 3. Five tricky “gotcha” questions

**G1. “Does your benchmark prove the segment tree is always better?”**
No — and I would not claim that. At n = 32 the naive array is faster on build, update, and query, and it uses less peak memory (4.74 KiB versus 7.78 KiB). Even at n = 1,000 the naive update is slightly faster (3.647 µs versus 4.288 µs); only the tree's query is faster there (2.502 µs versus 3.401 µs). The tree also builds more slowly and uses more memory. What the experiment supports is a measured advantage for large n with many operations on this system, not a universal rule.

**G2. “Your oracle is `NaiveArray`. If `NaiveArray` is wrong, your tests pass for the wrong answer. What then?”**
That is a fair criticism. Differential testing can share a bug if the oracle is wrong. I reduce that risk because `NaiveArray` is a direct loop that is easy to inspect, the fixed tests assert hand-computed expected values, and `validate()` independently checks the tree's structural invariant. But it is not a machine-checked proof of correctness; the design document gives the induction argument, and the tests are evidence, not a formal verification.

**G3. “A query calls `_push`, so a read changes the tree. Is that safe? Is it thread-safe?”**
It is safe in the stated single-threaded contract, because it changes the representation, not the logical meter values. The sums are preserved: pushing only moves a tag that was already included in the parent sum. It is not thread-safe: a query can write `tree` and `lazy`, so concurrent readers could race. I would need locking, or a persistent data structure, to support concurrency.

**G4. “You allocate two `4n` lists, so shouldn't memory be about 8×, not 3×?”**
The slot count is `8n` versus `n`, but a Python list stores references, many slots stay zero or point to shared small integers, and `tracemalloc` counts Python allocations for the input array plus both structures. The measured ratio is 2.85× at n = 1,000 and 2.98× at n = 1,000,000. “About 3×” is the empirical result on this setup, not a claim that slot count equals byte count.

**G5. “Is the 326× speed-up statistically significant or universal?”**
No. It is a ratio of medians from five repeats on one machine and one implementation, with no confidence interval or significance test. The ratio also changes with n: at n = 1,000 the tree's update is slower than the naive update. I present 326× as an order-of-magnitude observation at n = 1,000,000, not a portable constant.

---

## 4. `segtree.py` function by function

### The mental model

- `tree[node]` is the sum of the array segment owned by that node.
- `lazy[node]` is a pending addition that is already counted in `tree[node]` but not in the children.
- Node 1 owns `[0, n-1]`. The children of node `i` are `2*i` and `2*i+1`.
- `_build` fills the sums bottom-up.
- `_apply` changes a node that is fully covered by an update.
- `_push` moves a pending tag down one level.
- The public methods validate the range, then call a recursive worker.

### Function table

| Function | What it does in plain words |
|---|---|
| `SegmentTree.__init__` | Copies the values, rejects an empty array, allocates `tree` and `lazy` with `4n` slots each, and calls `_build`. |
| `SegmentTree.__len__` | Returns `n`, the number of meters. |
| `SegmentTree._build` | Recursively fills `tree`: a leaf gets one value; an internal node gets the sum of its two children. |
| `SegmentTree._apply` | Applies a full-cover update: adds `delta * segment_length` to `tree[node]` and adds `delta` to `lazy[node]`. Does not touch children. |
| `SegmentTree._push` | Moves `lazy[node]` into both children, checks the parent sum, and clears the parent tag. A zero tag is a no-op. |
| `SegmentTree.range_add` | Validates `[left, right]`, then calls `_range_add(1, 0, n-1, ...)`. |
| `SegmentTree._range_add` | Full cover → `_apply` and return. Partial cover → `_push`, recurse into overlapping children, rebuild the parent from its children, assert the invariant. |
| `SegmentTree.range_sum` | Validates `[left, right]`, then calls `_range_sum(1, 0, n-1, ...)`. |
| `SegmentTree._range_sum` | Full cover → return `tree[node]`. Partial cover → `_push`, then add the results from the overlapping children. |
| `SegmentTree.validate` | Starts the O(n) structural check at the root. |
| `SegmentTree._validate_node` | Recursively checks Invariant 1 for every internal node; leaves are skipped. |
| `validate_range` (in `validation.py`) | Checks endpoint types, `n > 0`, `0 <= left <= right < n`; raises `ValueError` before mutation. |

### What each function actually does

**`__init__`** does `data = list(values)`, raises `ValueError` if the list is empty, stores `self.n`, creates `self.tree = [0] * (4 * self.n)` and `self.lazy = [0] * (4 * self.n)`, then calls `self._build(1, 0, self.n - 1, data)`. The input is copied so a caller cannot mutate the internal array by accident.

**`_build`** is the only function that fills the tree from the original values. At a leaf (`lo == hi`) it stores `values[lo]`. At an internal node it computes `mid = (lo + hi) // 2`, builds the left child on `[lo, mid]` and the right child on `[mid+1, hi]`, then sets `tree[node] = tree[left] + tree[right]`. All tags start at zero, so no push is needed during build.

**`_apply(node, lo, hi, delta)`** is the “combine” operation. The node is fully covered, so every element in its segment changes by `delta`. The sum changes by `delta * (hi - lo + 1)`, and the tag records the same `delta` for the children. This is Invariant 3: `tree[node]` and `lazy[node]` are updated together, so the node's sum always includes its pending tag.

**`_push(node, lo, hi)`** is the “distribute” operation. It reads `tag = lazy[node]`; if the tag is zero, it returns immediately. If the node is not a leaf, it computes `mid`, calls `_apply` on the left child with `tag` and on the right child with `tag`, then asserts `tree[node] == tree[left] + tree[right]`. That assertion holds because the tag was already inside `tree[node]`; the children have now caught up. Finally it sets `lazy[node] = 0`. If the node is a leaf, it simply clears the tag; there are no children, and the leaf sum is already correct.

**`range_add(left, right, delta)`** calls `validate_range(self.n, left, right)` first. Only after validation does it call `_range_add(1, 0, self.n - 1, left, right, delta)`. That ordering is deliberate: an invalid update must not change anything.

**`_range_add`** has two cases:

1. **Full cover:** `ql <= lo` and `hi <= qr`. The node's segment is completely inside the update, so `_apply` changes the node and returns. Children are not visited.
2. **Partial cover:** call `_push` so the children are up to date, compute `mid`, recurse into the left child only if `ql <= mid`, recurse into the right child only if `qr > mid`, then rebuild `tree[node] = tree[left] + tree[right]` and assert the parent/child invariant. The parent's tag is zero after `_push`, so rebuilding from children is correct.

**`range_sum(left, right)`** validates and calls `_range_sum(1, 0, self.n - 1, left, right)`.

**`_range_sum`** also has two cases. On a full cover it returns `tree[node]` directly; that sum already includes every tag applied to the node. On a partial cover it calls `_push` first, then adds the results of the overlapping children. A query can push tags even though it does not change any meter value; pushing changes only the representation.

**`validate()` / `_validate_node`** walk the tree and check `tree[node] == tree[left] + tree[right] + lazy[node] * (hi - lo + 1)` for every internal node. They are O(n), intended for tests and debugging, not for the hot path. Leaves are skipped because they have no children.

### Worked example by hand on eight values

Hand example — not benchmark data. Start with:

```text
index:   0  1  2  3  4  5  6  7
value:   3  1  4  1  5  9  2  6
sum = 31
```

For n = 8, the tree uses nodes 1–15 (slot 0 is unused, and the arrays have 32 slots). The segments are:

| Node | Segment | Node | Segment |
|---:|---|---:|---|
| 1 | [0, 7] | 9 | [1, 1] |
| 2 | [0, 3] | 10 | [2, 2] |
| 3 | [4, 7] | 11 | [3, 3] |
| 4 | [0, 1] | 12 | [4, 4] |
| 5 | [2, 3] | 13 | [5, 5] |
| 6 | [4, 5] | 14 | [6, 6] |
| 7 | [6, 7] | 15 | [7, 7] |
| 8 | [0, 0] | | |

Initial `tree` values: node 1 = 31, node 2 = 9, node 3 = 22, node 4 = 4, node 5 = 5, node 6 = 14, node 7 = 8, and the leaves are 3, 1, 4, 1, 5, 9, 2, 6. Every `lazy` value is 0.

#### Step 1: `range_add(2, 5, 3)`

We add 3 to indices 2, 3, 4, and 5. The logical array becomes:

```text
index:   0  1  2  3  4  5  6  7
value:   3  1  7  4  8 12  2  6
sum = 43
```

Trace:

- Node 1 `[0, 7]` is only partly covered, so `_push(1)` sees tag 0 and does nothing. `mid = 3`. The update overlaps both sides, so recurse left and right.
- Node 2 `[0, 3]` is partly covered. `_push(2)` sees 0. `mid = 1`. Since `ql = 2 > 1`, the left child `[0, 1]` is skipped; recurse right into node 5.
- Node 5 `[2, 3]` is fully inside `[2, 5]`. `_apply(5, 2, 3, 3)` sets `tree[5] = 5 + 3*2 = 11` and `lazy[5] = 3`. Stop. **The tag is stored at node 5.**
- Node 3 `[4, 7]` is partly covered. `_push(3)` sees 0. `mid = 5`. Since `ql = 2 <= 5`, recurse left into node 6; since `qr = 5 > 5` is false, the right child `[6, 7]` is skipped.
- Node 6 `[4, 5]` is fully inside `[2, 5]`. `_apply(6, 4, 5, 3)` sets `tree[6] = 14 + 3*2 = 20` and `lazy[6] = 3`. Stop. **The tag is stored at node 6.**
- Rebuild node 2: `tree[2] = tree[4] + tree[5] = 4 + 11 = 15`.
- Rebuild node 3: `tree[3] = tree[6] + tree[7] = 20 + 8 = 28`.
- Rebuild node 1: `tree[1] = tree[2] + tree[3] = 15 + 28 = 43`.

After the add, the important state is:

| Node | Segment | `tree` | `lazy` |
|---:|---|---:|---:|
| 1 | [0, 7] | 43 | 0 |
| 2 | [0, 3] | 15 | 0 |
| 5 | [2, 3] | 11 | **3** |
| 6 | [4, 5] | 20 | **3** |
| 3 | [4, 7] | 28 | 0 |

Only nodes 5 and 6 carry tags. Their children still hold the old values, but that is fine: `tree[5]` and `tree[6]` already include the +3.

#### Step 2: `range_sum(3, 4)`

The expected answer is `A[3] + A[4] = 4 + 8 = 12`.

Trace:

- `_range_sum(1, 0, 7, 3, 4)` is partial. `_push(1)` sees 0. `mid = 3`; recurse left into node 2 and right into node 3.
- Node 2 `[0, 3]` is partial. `_push(2)` sees 0. `mid = 1`; since `ql = 3 > 1`, skip the left child; recurse right into node 5.
- Node 5 `[2, 3]` is partial for the query `[3, 4]`. **This is where the tag is pushed.** `_push(5)` reads `tag = 3`, applies it to both children:
  - node 10 `[2, 2]`: `tree[10] = 4 + 3 = 7`, `lazy[10] = 3`
  - node 11 `[3, 3]`: `tree[11] = 1 + 3 = 4`, `lazy[11] = 3`
  - assert `tree[5] = 11 == 7 + 4`
  - `lazy[5] = 0`
  Then `mid = 2`; `ql = 3 > 2`, so skip node 10; recurse into node 11. Node 11 is fully covered, so it returns `tree[11] = 4`.
- Node 3 `[4, 7]` is partial. `_push(3)` sees 0. `mid = 5`; recurse left into node 6; `qr = 4 > 5` is false, so skip node 7.
- Node 6 `[4, 5]` is partial for `[3, 4]`. **The second tag is pushed here.** `_push(6)` reads `tag = 3`:
  - node 12 `[4, 4]`: `tree[12] = 5 + 3 = 8`, `lazy[12] = 3`
  - node 13 `[5, 5]`: `tree[13] = 9 + 3 = 12`, `lazy[13] = 3`
  - assert `tree[6] = 20 == 8 + 12`
  - `lazy[6] = 0`
  Then `mid = 4`; `ql = 3 <= 4`, so recurse into node 12. Node 12 is fully covered, so it returns `tree[12] = 8`; `qr = 4 > 4` is false, so node 13 is not visited.
- Total: `4 + 8 = 12`. Correct.

After the query, the logical values are still `[3, 1, 7, 4, 8, 12, 2, 6]`; the query did not change any meter. But the tags have moved down:

| Node | Segment | `tree` | `lazy` |
|---:|---|---:|---:|
| 5 | [2, 3] | 11 | 0 |
| 6 | [4, 5] | 20 | 0 |
| 10 | [2, 2] | 7 | **3** |
| 11 | [3, 3] | 4 | **3** |
| 12 | [4, 4] | 8 | **3** |
| 13 | [5, 5] | 12 | **3** |

The tags now sit on leaves. That is harmless: each leaf's sum already includes its +3, and `_push` on a leaf simply clears the tag because there are no children. If you immediately ran `range_sum(2, 5)`, it would return `tree[5] + tree[6] = 11 + 20 = 31`, which equals `7 + 4 + 8 + 12`. Nothing was double-counted.

---

## 5. One-page cheat sheet

### Complexities

`k = r - l + 1` is the number of elements in the requested range.

| | `NaiveArray` | `SegmentTree` |
|---|---|---|
| Build | Θ(n) — copy the values | Θ(n) — fill `4n` slots and build the tree |
| `range_add` | Θ(k), worst case Θ(n) for a full range | Θ(log n) worst case; a full-cover update is O(1) |
| `range_sum` | Θ(k), worst case Θ(n) for a full range | Θ(log n) |
| Auxiliary memory | Θ(n) — one list | Θ(n) — two `4n` lists plus O(log n) recursion |
| Negative deltas | Same loop, works directly | Same `_apply`, works directly |

### Measured numbers at n = 1,000,000

Median of five repeats, `deliverables/data/results.csv`, Apple M4 / CPython 3.15.2.

| Metric | `NaiveArray` | `SegmentTree` | Comparison |
|---|---:|---:|---|
| Build | **1.381 ms** | **110.599 ms** | about 80.1× slower to build |
| Update per op | **5.348 ms** | **16.399 µs** | about 326.1× faster |
| Query per op | **3.463 ms** | **11.742 µs** | about 294.9× faster |
| Peak memory | **46.19 MiB** | **137.73 MiB** | about 2.98× more memory |

Ratios are computed from the medians in the table; they are not separate measurements.

### Supporting rows you may be asked about

| Case | Naive build / update / query | Tree build / update / query | Peak memory (naive / tree) |
|---|---|---|---|
| tiny, n = 32 | 1.292 µs / 258.3 ns / 210.4 ns | 8.084 µs / 1.508 µs / 726.7 ns | 4.74 / 7.78 KiB |
| scaling, n = 1,000 | 2.625 µs / 3.647 µs / 3.401 µs | 111.584 µs / 4.288 µs / 2.502 µs | 50.73 / 144.52 KiB |
| large n, n = 100,000, random ranges | 139.667 µs / 508.322 µs / 367.838 µs | 11.212 ms / 10.913 µs / 5.777 µs | 4.58 / 13.73 MiB |
| adversarial, n = 100,000, `[1, n-2]` | 137.125 µs / 1.775 ms / 1.420 ms | 11.320 ms / 8.014 µs / 4.229 µs | 4.58 / 13.74 MiB |

At n = 1,000 the naive update is still slightly faster; the tree's query is already faster. At n = 32 the naive array wins on build, update, and query. That is why the conclusion is workload-based, not “always use the tree”.

### Things to say if you blank

- “`tree[node]` is the segment sum; `lazy[node]` is an addition already counted in that sum but not yet pushed to the children.”
- “Full cover: combine. Partial cover: push.”
- “Pushing does not change the parent sum; it only moves the tag down.”
- “Build is O(n) for both; the tree's constant is larger because of the two `4n` lists and recursion.”
- “The tree wins per operation at large n; the naive array wins at tiny n.”
- “Tests compare against the naive oracle and check structure; they do not prove every possible input or any performance claim.”
- “All numbers are medians of five repeats on one Apple M4; they are not universal constants.”

### One-sentence conclusion

For a large array with many range operations, the lazy segment tree is the measured default in this experiment; for a tiny array with few operations, the naive array is the better measured choice.
