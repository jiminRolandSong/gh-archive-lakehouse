# ADR-013: Layout experiment scope = E1–E5 (E6 excluded)

[한국어](013-experiment-scope.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16). **Revised 2026-11-28**: E3 build method fixed from spike results, E2 measurement notes added
- Questions resolved: Q4-1, Q4-2

## Decision
| ID | What changes | Comparison | Status |
|---|---|---|---|
| E1 | Partitioning | none vs `day(created_at)` | Required (first round) |
| E2 | File size | before compaction (small files) vs after | Required (first round) |
| E3 | Sorting | none vs sorted by `repo_id` | Required (**second round**, ADR-015) |
| E4 | Column selection | `SELECT *` vs only the needed columns | Required (first round) |
| E5 | Storage form | bronze JSON vs silver columns (label query) | Required (first round) |
| E6 | Snapshot accumulation | no cleanup vs 7-day cleanup | **Excluded** |

- The fixed engine for layout experiments is DuckDB (local copy, ADR-011). To show that bytes scanned equal cost, E1 and E4 are also measured on Athena.

## How to build the E3 sorted table = sort in DuckDB → write with PyIceberg (decided)
- The base pipeline has no sort (ADR-007), so the sorted table is built separately as an **experimental variant table**.
- Phase 1 spike #7 (2026-11-22): **Athena CTAS `ORDER BY repo_id` doesn't work.** Building July 22 (3.93M rows) with CTAS, only the minimum repo_id differed among the 3 files; the maximum was about 1.309 billion in all three, so the ranges overlapped almost entirely. It seems Athena splits the write across workers and the global sort order isn't kept per file (cause is a guess). Whether row groups inside a file are sorted was not checked.
- So, as in the original fallback, **sort in DuckDB and write a table into the same catalog (Glue) with PyIceberg.** PyIceberg write behavior is checked when E3 starts (second round).
- Check: confirm from metadata (`lower_bounds`/`upper_bounds` in `$files`) that per-file repo_id min/max ranges don't overlap or shrank a lot. Don't assume it's sorted.

## E2 measurement notes (added 2026-11-28)
- The "small files" side is built as an experimental variant table. The base pipeline replaces a day's partition at once (ADR-007 §2), so small files don't accumulate naturally.
- When counting files, count data files and delete files separately. Athena `$files` shows only data files, so delete files are checked with the `$snapshots` summary and `$manifests`.

## Why E6 is excluded
- Meaningful differences need days to weeks of waiting for snapshots to accumulate. The core principles (pruning, file count, sorting, columnar storage, semi-structured cost) are all covered by E1–E5.
