# ADR-031: Phase 5 layout experiment variant tables, E5 query location, DuckDB scan evidence

[한국어](031-phase5-layout-experiments.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-12-06)
- Related: ADR-013 (experiments E1–E5), ADR-029 (fixed tables per scale), ADR-030 (differences within measurement error), ADR-011, 017 (data location, EC2), ADR-004 (bronze)

## Background
- ADR-013 decided what to compare (E1–E5), and ADR-029 set the frame "adding a layout = `bench_layouts` + CTAS SQL in `bench/layouts/<layout>/`".
  Not yet decided: how to actually build the variant tables, where to put E5's bronze query (v1 is frozen), and how to keep the evidence for the E1 and E2 root-cause analysis (files and bytes DuckDB read).
- First-round scope: E1, E2, E4, E5 × DuckDB, E1, E4 × Athena, scales S and M (ADR-015). E3 (sorting) and L are second round.

## Decision 1: Variant tables are copied from the fixed table (`silver_day`)

| Layout ID | Experiment | How it's built | Source | Tables it holds |
|---|---|---|---|---|
| `silver_day` (existing) | Baseline for every experiment | ADR-029 | Production silver | `silver_events`, `silver_pr_labels` |
| `silver_nopart` | E1 | CTAS without the partition only. File count and size are left as Athena writes them and recorded from `$files` | `gh_archive_bench_silver_day_<scale>` | `silver_events` |
| `silver_hourly` | E2 | Create an empty table partitioned by `day(created_at)`, then **INSERT one hour at a time** (S = 24 times, M = 168 times) | `gh_archive_bench_silver_day_<scale>` | `silver_events` |
| `bronze_day` | E5 | CTAS partitioned by `day(created_at)`, same columns as production bronze (payload as a JSON string) | Production `gh_archive_bronze.bronze_events` | `bronze_events` |

- **Why the source is `silver_day` rather than production silver**: the way the tables are built guarantees that the two compared tables hold the same rows. Production silver changes daily and is VACUUMed.
  bronze has no fixed copy, so it comes from production bronze. bronze_day has slightly more rows than silver_day (deduplication happens in silver; spike M: 27,849,201 vs 27,849,189). Results are compared by Q4 result hash, not row count (Decision 2).
- **Why E2 is built with hourly INSERTs**: it imitates the shape of data written as it arrives each hour, before compaction. The base pipeline replaces a day's partition at once, so small files don't appear (ADR-013 E2 notes).
  Athena can write several files per INSERT, so the actual file count is counted from `$files` and recorded. The 168 INSERTs run from a script instead of the console (`--allow-cloud` required, run by a person). The SQL lives in a `.sql` file and the hour range is passed as Athena execution parameters (no string building, CLAUDE.md §4).
  Each INSERT creates a snapshot, so the "build record" notes the last snapshot ID. This table gets no OPTIMIZE or VACUUM (small files are the subject of the experiment).
- **Why E1's file counts aren't matched**: matching file counts exactly with Athena is hard and complicates the procedure. Instead, file counts and sizes are recorded and used in the root-cause analysis.
  Expect this: if data is stored in date order, DuckDB may skip some data via Parquet row group min/max even without partitions. If that happens, report it openly as "in-file statistics did the partition's job".
- **E4 has no new table**: compare Q7a (`SELECT *` side) and Q7b (two columns) on `silver_day`. Compare values measured in the same round.
- Variant tables hold only the tables their experiment's queries read (E1 Q5 and E2 Q1–Q3 only `silver_events`, E5 Q4 bronze only `bronze_events`). The runner knows which tables and queries each layout uses.
- The Glue database naming rule (`gh_archive_bench_<layout>_<scale>`) and "never changed after creation" are as in ADR-029. Scales: XS (laptop development), S, M.
- Cost (estimate): for `silver_hourly` M, each of the 168 INSERTs may read a day's partition (about 113 MB), up to about 19 GB ≈ $0.10. `bronze_day` M reads 7 days of bronze (about 2.4 GB) once ≈ $0.012. The rest is under 1 cent. None hits the workgroup per-query scan limit (10 GB).

## Decision 2: The E5 bronze query lives in `bench/queries/e5/` and is frozen too
- File: `bench/queries/e5/duckdb/q4_label_usage.sql`. It answers the same question as v1 Q4 (daily Top 20 labels by number of PRs with the label, ADR-016) by parsing the payload JSON of `bronze_events`.
  - Supplement 2026-12-06 (phase 5 PR 3): the file was first named `q4_label_usage_bronze.sql`, but it was decided to keep the query name the same as v1 and distinguish it by folder (query set `e5`). Because the result rows' `query` is the same `q4_label_usage`, `check_consistency.py` compares the hashes of silver Q4 and bronze Q4 without changes. The result rows' `query_set` (v1 / e5) and `layout_id` tell them apart. Query sets per layout are in `LAYOUTS` in `bench/engines/common.py`.
- v1 isn't touched. The new file's hash is added to the frozen list, guarded by the test. Why not v2: copying all of v1 would create copies of the same queries and split engine comparison results across query versions.
- **Consistency**: E5 measurements are valid only if bronze Q4 and silver Q4 (v1) have the same result hash at the same scale. If they differ, mark them invalid and investigate (CLAUDE.md §5-7).
- E5 is measured only on a DuckDB local copy. bronze is not benchmarked on Athena (CLAUDE.md §6, ADR-004).

## Decision 3: Files and bytes read by DuckDB are recorded once, separately from measurement
- The E1 and E2 root-cause analysis needs "how many files and bytes were read". Athena already has bytes scanned in its result rows.
- For DuckDB, after the timing measurements finish, profiling (EXPLAIN ANALYZE or profile output) runs **once, separately** for each table and query, saved to `bench/results/explain_duckdb_<timestamp>.jsonl`. It doesn't affect the measured times.
- Which items DuckDB 1.5's iceberg reader puts in the profile (files read, files skipped, bytes read) is checked in the implementation PR, and only items actually confirmed are recorded. If bytes aren't reported, "the list and sizes of files matching the query condition" are computed from the Iceberg manifest instead, and that is marked in the results.

## Decision 4: How results are judged
- If the difference between two layouts' medians is within the reproducibility threshold, it is written as "no difference" (ADR-030 Decision 2).
- At S, E1 has no partition to skip, so "no difference" is the baseline (ADR-029 Decision 4). The difference is seen at M.
- Unexpected results are summarized openly in a separate section (design phase 5).

## What we accept
- If file counts differ between the two E1 tables, the "partition" and "file count" effects mix. They are separated using the file count and size records and the Decision 3 evidence.
- `silver_hourly` takes time to build with 168 INSERTs (seconds to tens of seconds each, run automatically by a script).
- bronze_day comes from a different source than silver_day, so row counts differ slightly. Verified by the same answer (hash).
