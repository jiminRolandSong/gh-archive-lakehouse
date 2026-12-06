# ADR-022: dbt-athena incremental implementation (replace a date range), raw external table, silver_pr_labels partitioning

[한국어](022-dbt-athena-incremental.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-28)
- Makes concrete: ADR-007 §2 (incremental = replace a day's partition, implementation to be checked in phase 3), ADR-004 (layers), ADR-006 (schema, silver_pr_labels partitioning undecided)
- Implementation: phase 3 PR 3 (`macros/run_days.sql`, `models/bronze/`, `models/silver/`, `infra/terraform/main/raw_table.tf`)

## Decision 1: Incremental = delete a date range and insert it again (append + pre_hook DELETE)
- bronze_events, silver_events and silver_pr_labels are `incremental` with `incremental_strategy='append'`.
- The dates to process (UTC) come from the dbt variables `start_day` and `end_day` (both inclusive). If absent, **yesterday only**. The daily job and backfills use the same code.
- A `pre_hook` `DELETE`s that range from the target table, and the model builds and appends only that range's rows. Re-running the same range causes no duplicates (idempotent).
- Whole date partitions are deleted, so Athena handles it without delete files (spike #6). The check is as in ADR-007: `total-delete-files` = 0 in the `$snapshots` summary.
- On the first run (no table), the DELETE becomes an empty string, dbt skips it, and the table is created with that range.
- **`full_refresh=false`**: even with `--full-refresh`, these three models are not rebuilt. A rebuild would keep only this range and lose every other date.
- If the INSERT fails after the DELETE, that range stays empty. Re-running the same range fills it (retries and alerts come with the daily job, phase 3 step 5).

### Options considered
| Option | Why rejected |
|---|---|
| dbt-athena `merge` (unique_key = event_id) | merge-on-read creates position delete files on every run, and Athena can't remove them (ADR-007 §2) |
| dbt-athena `microbatch` | On Iceberg it uses MERGE internally (checked in dbt-athena 1.11.2 `incremental.sql`). Same reason as above |
| `insert_overwrite` | Hive tables only in dbt-athena |
| Rebuild everything daily (`table`) | bronze would re-read all raw data every day. The scan grows daily and soon exceeds the per-query limit (10 GB) |

## Decision 2: Read files up to 00:00–02:00 of the next day (late events)
- bronze reads all hourly files of the processed day plus **the next day's files from 00:00 to `late_hours` (default 2)**, and keeps only rows whose `created_at` is in the processed range.
- Rationale: the same event sometimes appears in two neighboring hourly files (12 duplicates across day boundaries in July M). File hour and event time can differ, so the day is decided by `created_at`, not the file path.
- Cost: the daily job must run after the next day's 02:00 file arrives (after the 02:15 UTC ingestion). Phase 3 step 5 sets the schedule accordingly.
- The raw partition filter lists each date as an equality condition. Partition projection reads only those paths.

## Decision 3: raw external table = Terraform (`aws_glue_catalog_table`)
- `gh_archive_raw.raw_events` is created with Terraform. Terraform already manages the Glue DB, and resources are created only with Terraform (CLAUDE.md §6).
- Partition projection (year/month/day/hour, two digits) means new files don't need to be registered.
- actor, repo, payload and created_at are declared as strings. The OpenX JSON SerDe returns objects as their original JSON strings. bronze preserves the original as is (ADR-004), and silver extracts only the columns it needs.
- Rejected: `CREATE EXTERNAL TABLE` via dbt `run-operation` (creates a resource outside Terraform).

## Decision 4: silver_pr_labels = day(created_at) partitions (resolves ADR-006 §3)
- Same `day(created_at)` partitioning as silver_events.
- Rationale: for Decision 1's "delete a date range" to run without delete files, date partitions are needed. Without partitions, the daily DELETE would leave delete files, or the whole table would have to be rebuilt daily (a full scan of bronze payload that grows every day).
- Cost: each day's file is small, tens of KB. The whole table is 0.6 MB at M, so there's no performance impact. The original proposal ("none, it's small") looked only at size.

## Other implementation rules
- The flow is raw → bronze → silver. Both silver tables are built from bronze.
- event_id deduplication happens in silver (one row per event_id, the one with the earliest `created_at`). Same rule as the Snowflake baseline (`bench/layouts/snowflake_native/02_silver_tables.sql`). bronze keeps the original as is.
- All tables are Iceberg + Parquet (zstd). Location: `s3_data_naming: schema_table_unique`.
- The v1 (Snowflake) models (staging, intermediate, marts) and v1 sources are disabled in `dbt_project.yml`. Phase 3 PR 4 rewrites them as gold.
- SQL checks: sqlfluff (athena dialect, jinja templater + dbt builtins). `macros/run_days.sql` uses dbt-only objects, so it is swapped for a stand-in macro during checks (`.sqlfluff`). CI also runs `dbt parse` (no connection).
- Backfill: the per-query scan limit is 10 GB, so all of July's raw data (about 15 GB gz) can't be done at once. It runs a week at a time.
