# ADR-029: Fixed benchmark tables per scale, runner file names, shape of Q5–Q7

[한국어](029-benchmark-scale-tables.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-29)
- Related: ADR-009, 016 (scales and fixed period), ADR-010 (measurement), ADR-011, 017 (data location), ADR-013 (layout experiments), ADR-014, 021 (query set v1), ADR-024 (daily job VACUUM)

## Background
- silver (`gh_archive_silver.silver_events`) holds all of July and gains one day every day from November. No document said how "M = 07-20 to 26" applies to each query.
- Every daily write to silver changes the snapshot ID, and the 7-day VACUUM means old snapshots can't be measured again. For the snapshot ID in result rows (CLAUDE.md §5-3) to be reproducibility evidence, tables that never change are needed.
- Phase 5 E1 (partitioned / not) and E2 (small files) are "same query, different table". This must work without copying SQL files per table and without building SQL strings (CLAUDE.md §4).

## Decision 1: Build a separate fixed table per scale

- Athena CTAS copies only the scale's range from silver into an Iceberg table. Columns, partitioning and compression match silver (`day(created_at)`, no sort, Parquet zstd). One data file per date partition (same layout as the daily job's silver, ADR-024).
- Queries read the whole table without date filters. The Snowflake baseline also read a whole table holding only M (ADR-021), so M result hashes can be compared directly.
- This layout's ID is `silver_day`. The build SQL and records are in `bench/layouts/silver_day/`.
- First round: XS (laptop development), S, M. L is second round (ADR-015).
- **Never changed after creation** (no INSERT, DELETE, OPTIMIZE, VACUUM). Rebuilding changes the snapshot ID, so a new record is added and not mixed with earlier results.
- The DuckDB local copy and PostgreSQL load also come from this table's files. All three engines read the same files.

## Decision 2: One Glue database per layout × scale, fixed table names

- Database name `gh_archive_bench_<layout>_<scale>` (e.g. `gh_archive_bench_silver_day_m`). The tables inside are always `silver_events` and `silver_pr_labels`.
- Benchmark SQL uses only table names, without a database. The runner picks where each engine reads:
  - Athena: `QueryExecutionContext.Database` of `StartQueryExecution`
  - DuckDB: views `silver_events`, `silver_pr_labels` pointing at the local copy's Iceberg metadata
  - PostgreSQL: loaded into a per-scale, per-layout schema and chosen with `search_path`
  - The same approach as the Snowflake baseline's session schema (`GH_ARCHIVE.BENCH`).
- Terraform creates the databases (`aws_glue_catalog_database.bench` in `infra/terraform/main/catalog.tf`). They are a separate resource from the daily job's `layer`, so the daily job role gets no permissions on them, and they aren't daily VACUUM targets (`INCREMENTAL_TABLES`). Tables are created by a person with CTAS (treated like dbt creating tables).
- Data location: `s3://<lake bucket>/bench/<layout>_<scale>/<table>/`.
- Phase 5 variant tables add a layout to `bench_layouts` and put their build SQL in `bench/layouts/<layout>/`.

Other options considered
- Date filters in every query: date filters would mix partition skipping (the E1 effect) into every query, and the "no partition" variant would read all of July and November. Snapshots would also change daily.
- One database + the runner substitutes table names in the SQL: needs an exception to the no-SQL-string-building rule.
- One database + SQL files copied per table: files multiply by engine × scale × layout, and copies risk drifting apart.

## Decision 3: Runner file names are `<engine>_engine.py`

- `duckdb_engine.py`, `athena_engine.py`, `postgres_engine.py`. Running `bench/engines/duckdb.py` as a script puts that folder first on the import path, so `import duckdb` loads the file itself instead of the library. The three engines follow the same naming rule.
- `snowflake_native.py` is archived, so it stays as is (ADR-027).

## Decision 4: Shape and values of Q5, Q6, Q7

Result columns are integers, dates and strings only, no ORDER BY (ADR-021). The exact SQL is written in the phase 4 DuckDB PR and fixed when v1 is frozen.

| Query | Experiment | Shape |
|---|---|---|
| Q5 one day | E1 | Aggregate by event type over rows whose `created_at` is **2026-07-22**. 07-22 is in every scale from XS to L. The S table holds only 07-22, so at S there's no partition to skip (no difference is the baseline; the difference shows at M) |
| Q6 one repository | E3 | Aggregate by date and event type for a single `repo_id`. Repository = **the repo_id with the most events in the XS range (07-22 14:00)** (ties → the smaller repo_id). Results appear at every scale. The actual value is found from the XS table in the DuckDB PR and fixed in a SQL comment with its rationale |
| Q7a `SELECT *` side | E4 | Returns one row of **aggregates that require actually reading all 7 columns** (e.g. `sum(length(col))` for string columns, `sum(col)` for numeric columns). No `count(*)` or `max()`, which could be answered from file statistics (min/max, null counts) alone |
| Q7b only the needed columns | E4 | The same kind of calculation as Q7a over only 1–2 columns |

- Why Q7 doesn't literally `SELECT *` all rows: the time to transfer millions of rows (and for Athena, writing the result file) would mix in, measuring transfer rather than storage structure (columnar storage).
- Why string `max()` is avoided: PostgreSQL string comparison depends on the database collation, so hashes could differ across engines.
- Q7a and Q7b split the single "Q7" item of query set v1 into two files (ADR-014's count of 7 queries stays).
