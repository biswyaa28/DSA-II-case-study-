# Case Study 131 — Deliverables

This folder contains the written deliverables for Case Study 131.

## Files

- `ALGORITHM_DESIGN.docx` — problem contract, pseudocode, correctness reasoning,
  three invariants, asymptotic analysis, and the lazy-tag explanation.
- `ANALYTICAL_REPORT.docx` — experimental setup, results table, the three
  benchmark graphs with interpretations, discussion, disagreement procedure,
  conclusion, limitation, and follow-up.
- `PRESENTATION.pptx` — exactly four slides: problem/approach, design/correctness,
  results with one graph, and recommendation/limitations/follow-up with paths.
- `VIVA_PREP.md` — spoken two-minute explanation, 22 likely viva questions,
  5 gotcha questions, a function-by-function walkthrough with a hand-worked
  example, and a one-page cheat sheet.
- `data/results.csv` — the complete measured data (median, min, max).
- `data/system_info.txt` — hardware/software information printed by the benchmark.
- `data/update_runtime_vs_n.png`, `data/query_runtime_vs_n.png`,
  `data/memory_vs_n.png` — the benchmark graphs.

## Number provenance

Every measured number in the DOCX and PPTX files is read from `results.csv` or
`system_info.txt`. The graphs are the benchmark outputs. Values displayed in
the documents are rounded for readability; `data/results.csv` retains the full
precision. No performance value was estimated or invented.

The analysis distinguishes theoretical complexity (O(n), O(log n), Θ(n)) from
the observed medians. The reported measurements come from the single system
recorded in `system_info.txt` and are not presented as universal constants.
