# CLAUDE.md: GH Archive Lakehouse Benchmark

[한국어](CLAUDE.md) · English

> Rules for coding agents working in this repository. This is an English translation for readers; the agent reads the Korean `CLAUDE.md`, which is the source if the two differ.
> Full design: `docs/phase0-design.md` / reasons for decisions: `docs/adr/`
> If asked to do work that conflicts with the design document or an ADR, don't proceed; tell the person where the conflict is.
> This repository (`gh-archive-lakehouse`) started fresh by copying only the needed files from the v1 repository `gh-archive-dbt` (the Snowflake pipeline) (ADR-019). v1 is not modified.

## 1. Project purpose

Store GH Archive events as Apache Iceberg tables on S3, measure **the same data with the same queries** while changing only the table storage and the query engine, and **explain the performance and cost differences in terms of storage structure**.

- The benchmark and the root-cause analysis are the main subject. The pipeline (dbt, orchestration, Streamlit) is the means of producing the data.
- Every PR is reviewed by the repository owner, and the reviewer **must be able to explain the code line by line**. Prefer readable code over clever code.

## 2. Architecture

```
GH Archive ─(EventBridge hourly)→ Lambda ─→ S3 raw/year=/month=/day=/hour=/
                                              │ Athena external table
                                              ▼
                       bronze_events (Iceberg, payload = JSON string)
                                              │ dbt-athena
                                              ▼
           silver_events (day partitions)   silver_pr_labels (1 label = 1 row)
                                              │ dbt-athena
                                              ▼
                       gold: 4 existing marts + daily_insights → Streamlit
Catalog: AWS Glue
Orchestration: MWAA Serverless (ADR-003, private VPC + NAT instance. dbt runs as a subprocess) — once a day: dbt build → (VACUUM, gold exports and insights in parallel)
Benchmark engines: DuckDB (local copy on EC2) · Athena (S3) · PostgreSQL (EC2, heap / index versions)
Measurement environment: development on the laptop (XS, S), official measurements on EC2 m7i.xlarge (created only for measuring, ADR-017)
Baseline: Snowflake native tables Q1–Q4 (once, before removal)
```

**Fixed design (changing it needs a new ADR)**
- Write engine Athena, catalog Glue (ADR-001)
- The Lambda only uploads to S3. No Snowflake code is kept (ADR-002, 008)
- silver has only the columns the benchmark queries use. event_id is a string (ADR-006)
- Partition `day(created_at)`, no sort, no compaction (each day is written at once, so one file per partition), snapshots kept 7 days (ADR-006, 007, 024)
- dbt incremental = DELETE a date range (`start_day`, `end_day`, default yesterday) in a pre_hook, then append. It also reads the next day's 00–02 hour files and filters by created_at. bronze and silver have `full_refresh=false`. silver_pr_labels is also partitioned by day (ADR-022)
- gold marts recompute only the 90 days (`gold_window_days`) up to the latest data date, every day. The v1 mart logic was ported to Athena syntax (ADR-023)
- Daily job = MWAA Serverless `gh-archive-daily` at 03:30 UTC: `dbt_build` (the day before the scheduled date, dates passed directly to dbt) → `maintain_tables` (VACUUM 7 days). No OPTIMIZE (one file per partition). Terraform creates the workflow as a CloudFormation stack; a person builds and uploads the code zip with `build_bundle.py`. Failure events or no success for 26 hours → SNS email, dashboard `gh-archive` (ADR-024)
- Daily insights = `generate_insights` (after dbt_build, in parallel with maintain_tables): 3 gold marts → Claude API (`claude-sonnet-5-5`, urllib) → `s3://<lake>/exports/insights/latest.json` and per-date files. API key in SSM SecureString `/gh-archive/anthropic-api-key` (set by a person with the CLI, outside Terraform) (ADR-025)
- Streamlit = reads only the `exports/gold/*.json` written by the daily task `export_gold` and the insights (`latest.json`; past dates from the per-date files, from 12-05, ADR-037). Read-only IAM user `gh-archive-streamlit` (GetObject on exports/* only; key created with the CLI and stored in Streamlit Secrets). No generate button, new Community Cloud app (ADR-026). Exception: the Benchmark tab reads `bench/report/output/second_round/dashboard.json` in the repository (ADR-035)
- Two Grafana Cloud dashboards: `GH Archive Pipeline` (CloudWatch) and `GH Archive Activity` (gold marts through Athena). No access key: Grafana assumes the read-only role `gh-archive-grafana`. Separate workgroup `gh-archive-grafana` (100 MB per query), no auto-refresh, alerts stay with CloudWatch and SNS (ADR-036)
- dbt runs once a day (ADR-015)
- Trino is not used. Snowflake is used **only for the baseline measurement (Q1–Q4) before removal**, then removed from the pipeline completely (ADR-008, 015)
- Snowflake was removed on 2026-11-29 (DB, warehouse, roles, S3 integration, v1 Lambda, ECR, roles, `airflow/`). Only the baseline measurement code and results (`bench/*snowflake*`) remain for the record. They can't be run again (ADR-027)
- Scope is split into first-round / second-round finish lines. Second-round work doesn't start before the first round is complete (ADR-015)
- The fixed period is **July 2026**: XS = 07-22 14:00 hour, S = 07-22, M = 07-20–26, L = 07-01–30 (ADR-016)
- PostgreSQL is measured with one configuration sized to the server (`shared_buffers` 4 GB, `work_mem` 256 MB, etc., no per-query tuning, actual values recorded in the results). Reproducibility thresholds are 5% for local engines / 15% for Athena; short queries pass if the difference is 0.05 s / 0.5 s or less (ADR-028). The main PG results use the ADR-028 settings; phase 6 also measures the defaults for Q1–Q3 × heap and index (ADR-030)
- The benchmark reads per-scale frozen tables: `silver_events` and `silver_pr_labels` in the Glue DB `gh_archive_bench_<layout>_<scale>` (copied from silver with CTAS, never changed after creation). SQL uses only table names; the runner picks the DB (Athena), views (DuckDB) or schema (PG). Runner files are `<engine>_engine.py` (ADR-029)
- Phase 5 variant tables (ADR-031): `silver_nopart` (E1, no partitions) and `silver_hourly` (E2, INSERT one hour at a time) are built from `silver_day`; `bronze_day` (E5) from the production bronze. Each holds only the tables its experiment reads. The E5 bronze query is `bench/queries/e5/duckdb/q4_label_usage.sql` (frozen; the query name is the same as v1, and it is valid only if its hash matches silver Q4). Tables, query sets and queries per layout are in `LAYOUTS` in `bench/engines/common.py`. Files and bytes read by DuckDB are recorded once, separately from the measurements
- Second-round measurements (ADR-033): before measuring, merge `bench/preregistration/<session date>.md` (cells to measure, judgment rules, expected directions) by PR. 3 rounds = round 1 is warm-up (not used for the check or tables), rounds 2 and 3 are used for the reproducibility check and direction confirmation, tables use round 3. Thresholds stay as in ADR-028. E2 gains `silver_day_rg24` (one daily file, about 24 row groups). The E3 sorted table `silver_day_sorted` is compared on Q6 with `silver_day_rg24`, built with the same settings. At L, state as a condition that the DuckDB files fit in memory while the PG heap may not. PG at L runs only Q1, Q5 and Q6 with a 10-minute limit per query ("over 10 minutes" if exceeded)
- Q4 is the daily Top 20 per label by "number of PRs with the label" (`count(distinct repo_id, pr_number)`) (ADR-016)
- Q1 ranks by the 7-day moving sum of distinct contributors (`rolling_7d_contributors`). Q2 uses first-activity-day cohorts, Q3 compares with the previous day (benchmark queries only; the gold marts keep monthly cohorts and 7-days-earlier comparisons). Benchmark query results have only integer, date and string columns, and no ORDER BY (ADR-021)
- Development and functional checks on the laptop (XS, S); official measurements kept in `bench/results/` only on EC2 m7i.xlarge On-Demand (us-east-1) (ADR-017)
- The phase 1 AWS spike used temporary Terraform in `infra/terraform/spike/`, destroyed at the end (ADR-018). In phase 2 the EC2 part moved to `main/` and the spike was deleted
- Terraform state is in S3 + native locking, bucket from `infra/terraform/bootstrap/`. The existing Lambda is not imported (its secrets would stay in state). Region us-east-1 (ADR-020)
- The working repository is `gh-archive-lakehouse`. v1 `gh-archive-dbt` is not touched. AWS resources (Lambda, EventBridge, raw bucket) are shared by both repositories, so the new Lambda is deployed after the Snowflake baseline measurement (ADR-019)
- PR labels expand `payload.labels` (the PR's full current label set). `payload.pull_request` has only id, url, number, head, base (GitHub Events API change of 2025-10, ADR-016)

## 3. Directory structure

```
ingestion/         Lambda ingestion code (S3 upload only), backfill.py, check_hour_sizes.py, download_hours.py
models/            dbt models (bronze, silver, gold)
macros/            dbt macros
orchestration/     MWAA Serverless daily job: YAML definition, pipeline.py, code zip build (ADR-003, 024)
streamlit_app.py   Dashboard. Reads only S3 exports/ JSON (ADR-026, no new features)
streamlit_benchmark.py  Benchmark tab. Reads only dashboard.json in the repository (ADR-035). Labels and explanations in streamlit_benchmark_text.py
grafana/dashboards/  Grafana Cloud dashboard JSON (the source). Export and commit changes made on screen (ADR-036)
insights/          Claude insights generation (kept as is)
bench/
  queries/v1/      7 frozen benchmark SQL queries (Q7 is q7a, q7b). Per-engine dialects in queries/v1/<engine>/. File hashes in FROZEN.json (tests/test_queries_frozen.py)
  queries/e5/      Bronze Q4 for experiment E5 (DuckDB only, frozen, ADR-031)
  engines/         Runner per engine. One file = one engine (duckdb_engine.py, athena_engine.py, postgres_engine.py, snowflake_native.py)
                   Exception: common.py = engine-independent shared functions (result hash, order shuffling, median summary, git info, appending results)
                   Exception: duckdb_profile.py = one-time DuckDB query profile record (files and rows read, separate from measurements, ADR-031 decision 3)
                   Exception: duckdb_tables.py = prepares the tables DuckDB reads (local copy or S3 location, view SQL). Shared by duckdb_engine.py and duckdb_profile.py
  layouts/         SQL that builds the benchmark tables. One folder per layout (silver_day = per-scale frozen tables, phase 5 variant tables)
  config/          Run settings (scale, repetitions, cold/warm, cost basis)
  fetch_tables.py  Downloads the per-scale frozen tables from S3 to data/bench/ (local copy for DuckDB and for loading PG)
  check_repro.py   Compares the medians of two rounds with the same settings (local 5% / Athena 15%, ADR-028), writes the verdict to repro_<time>.jsonl
  ec2/             Benchmark EC2 procedure (phases 5 and 6 in one session, second-round scope): setup.sh (6 layouts × S, M + silver_day L copies, PG settings, M and L load), run_session.sh (3 rounds → reproducibility check → evidence in a row, uploading to S3 after each step), run_round.sh (one round + environment record env_*), evidence.sh (structure, profiles, PG EXPLAIN), README.md. First round only: pg_default.sh (PG defaults), s3_compare.sh (DuckDB local vs S3)
  check_consistency.py  Compares result hashes across engines for the same scale and query in the result files, writes the verdict to consistency_<time>.jsonl (exit code 1 on mismatch)
  make_layout_tables.py  Builds the phase 5 variant tables in the order of bench/layouts/<layout>/<scale>.sql and records the results in data/layout_records/ (--allow-cloud, run by a person)
  insert_hourly.py Fills the E2 variant table silver_hourly one hour at a time with INSERT (ADR-031, --allow-cloud, run by a person)
  write_pyiceberg_tables.py  Builds the second-round variant tables silver_day_rg24 (E2 row group control) and silver_day_sorted (E3) from the silver_day copy with DuckDB → PyIceberg (ADR-033, --allow-cloud, run by a person. Dependencies in requirements-write.txt)
  inspect_files.py Records files, row groups (created_at and repo_id ranges) and per-column sizes of a local copy → files_*.jsonl (no queries, no time columns, ADR-031 decision 3). SQL in inspect/
  pg_load.py       Loads a local copy into the PostgreSQL schema <layout>_<scale>_<heap|index> and records load and index times and sizes
  results/         Measurement result JSONL (append-only, never edit or delete)
  report/          Results → tables/charts. direction.py = confirms the direction of unstable cells (ADR-032). layout_report.py (phase 5, calculations in layout_calc.py, experiment definitions in layout_experiments.py) → report/output/phase5_layout.md, phase5_<experiment>.png,
                   engine_report.py (phase 6, calculations in engine_calc.py, table fragments in engine_markdown.py) → report/output/phase6_engines.md, phase6_<scale>.png (warm), phase6_<scale>_cold.png. Break-even assumptions in config/breakeven.toml
                   dashboard_data.py → report/output/second_round/dashboard.json (for the dashboard Benchmark tab, ADR-035; a test fails if it differs from the result files)
                   readme_charts.py (text in readme_charts_text.py) → README charts readme_*.png (English) and readme_*.ko.png (Korean) from dashboard.json
  CACHES.md        Per-engine caches and how to make a cold state (only what was actually verified)
infra/terraform/   AWS resources (including the benchmark EC2 module)
  bootstrap/       Terraform state bucket (local state, applied once, ADR-020)
  main/            Production resources (S3 backend): raw bucket (imported), lake bucket, Glue DB and raw external table, Athena workgroup, Budgets, ingestion Lambda and schedule, daily job network (VPC, NAT instance), MWAA role, code bucket, benchmark EC2 (create_bench_ec2), Grafana read role and workgroup (grafana.tf)
docs/
  phase0-design.md
  adr/
  architecture/    README diagram. architecture.py (Diagrams) generates the two PNGs (English, Korean). Regenerate them when the architecture changes
  spike/           Phase 1 spike results
bench/spike/       Measurement scripts for the phase 1 spike (size table, etc.)
```

## 4. Code rules

**Simplicity**
- Python 3.12, standard library first. If you add a dependency, give the reason in one line in the PR description.
- Don't build abstractions (base classes, plugin registries, decorators) before the same pattern appears three times. The 3 engine runners look similar but stay as separate functions.
- A function does one thing. If a file goes over 300 lines, propose splitting it.
- No metaprogramming, dynamic imports or implicit global state.
- SQL is not built by string concatenation; it lives in `.sql` files.

**PRs**
- One PR = one purpose. Don't mix feature work and refactoring.
- PR description format: What / Why / How it was verified / Where the reviewer should look closely / Checklist of the phase's completion criteria.
- When you reach a point that needs a design decision, don't decide on your own; leave it in the PR description under a "Decision needed" section.

**Document language (decided 2026-12-06)**
- ADRs (`docs/adr/`), results analysis documents (`docs/phase*-results.md`), the design document (`docs/phase0-design.md`), `bench/ec2/README.md`, `orchestration/mwaa/README.md`, this file (`CLAUDE.md` → `CLAUDE.en.md`), runbooks (`docs/runbooks/`, except `remove-snowflake.md`) and the `docs/pipeline` documents have a Korean original and an English version with the same name ending in `.en.md` (only `pipeline.md` is the reverse: English original + `pipeline.ko.md`). README: `README.md` English, `README.ko.md` Korean.
- When you write or change one of these documents, change **the other language version in the same PR**. A new ADR also gets a line in the `docs/adr/README.md` list.
- Put a one-line link to the other language version at the top of each English file. Numbers must match the original (only unit notation changes).
- Generated reports (`bench/report/output/`) stay in Korean.

**Tests and quality**
- Pass `ruff check`, `ruff format --check`, `sqlfluff lint`
- Add pytest for new logic
- When changing dbt models, `dbt build` must pass at XS scale (1 hour)

## 5. Benchmark rules (followed most strictly)

1. `bench/queries/v1/` is **frozen** (2026-11-29, guarded by `FROZEN.json` and a test). If a change is needed, create `v2/` and write an ADR.
2. `bench/results/` is append-only. Never edit or delete existing results.
3. Recorded automatically in every result row: engine and version, hardware, data location, Iceberg snapshot ID, layout ID, scale, cold/warm, repetition number, git SHA, timestamp.
4. **No result cache is used in any measurement.**
5. 5 cold runs, 5 warm runs (excluding 1 warm-up). The representative value is the median; min and max are also recorded (ADR-030. Results up to 2026-12-05 used 3 cold runs). If the difference between two settings is within the reproducibility threshold, write "no difference". For cells that failed the reproducibility check (unstable), write a direction conclusion only if every round differs by more than 1.3× in the same direction, and give the size only as a per-round range (ADR-032). Second-round measurements drop round 1 as a warm-up and judge on rounds 2 and 3 (ADR-033).
6. Shuffle the query order every round. Never run engines at the same time.
7. If results across engines (row count + hash of sorted results) differ, mark that measurement invalid and investigate the cause.
8. Never copy numbers by hand. Tables and charts are generated from the result files by `bench/report/`.
9. Layout experiments fix the engine and change only the storage; the engine comparison fixes the table and changes only the engine. Never mix them in one experiment.
10. The fixed period is July 2026 (UTC, ADR-016). Scales XS/S/M/L = 07-22 14:00 hour / 07-22 / 07-20–26 / 07-01–30.
11. Cost: Athena = TB scanned × $5 (10 MB minimum per query). DuckDB and PG = hourly price of the EC2 used for measuring (m7i.xlarge) × run time (price and lookup date in `bench/config/`). Snowflake baseline = credits × run time (with 60 s minimum billing). Also store the raw numbers (run time, bytes scanned). Record that transferring the local copy costs 0 because it is in the same region.
12. PostgreSQL is measured in two layouts, heap (no indexes) and index (`created_at` BRIN, `repo_id` B-tree), and index build time and size are recorded.
13. The Snowflake baseline is shown separately from the engine comparison table as "previous architecture".
14. Times measured on the laptop are not kept in `bench/results/`. Storage structure and profile records that are not time measurements (`files_*`, `explain_duckdb_*`) may be kept even if made on the laptop (decided 2026-12-06; profile latency is for reference only). The hardware column of each result row records the instance type and disk settings (gp3 100 GB, 50 GB up to the first round; 3,000 IOPS, 125 MB/s).

## 6. Cost and cloud safety rules

- Cloud resources are created only with Terraform. No manual creation in the console.
- Commands that cost money (`terraform apply`, Athena benchmark runs, MWAA deployments) are **never run by the agent**. Write the commands in the PR or message for a person to run.
- Benchmarks against cloud engines must not run without the `--allow-cloud` flag.
- The benchmark EC2 is created only for measuring. Its user data includes automatic shutdown (default 3 hours), and afterwards `terraform destroy` removes it, disk included. No Spot.
- Athena queries on bronze (JSON) multiply the cost. bronze experiments use the DuckDB local copy.
- The Athena workgroup has a per-query scan limit, and the account has a Budgets alert.
- Secrets never go into code, logs or result files. CI accesses AWS through OIDC.

## 7. Out of scope (what we don't do)

- New features in Streamlit or the Claude insights (exceptions: the Benchmark tab, ADR-035; the date picker for past insights, ADR-037)
- Adopting Trino or Spark. Using Snowflake for anything but the baseline measurement
- Adding engines, catalogs or experiments that were not requested (the E6 snapshot accumulation experiment was dropped)
- Optimizing the performance of the code being measured

## 8. Common commands (filled in during implementation)

```bash
make dbt-build SCALE=XS
make fetch LAYOUT=silver_day SCALE=s   # download the local copy of a frozen table (laptop: XS and S only; M on EC2)
make bench ENGINE=duckdb LAYOUT=silver_day SCALE=M   # official EC2 measurement uses ARGS=--official. Laptop results go to data/bench_dev_results/
make bench ENGINE=athena LAYOUT=silver_day SCALE=s ARGS=--allow-cloud   # Athena costs money; --allow-cloud is required
make fetch LAYOUT=bronze_day SCALE=s && make bench ENGINE=duckdb LAYOUT=bronze_day SCALE=s   # phase 5 variant tables work the same way (silver_nopart, silver_hourly, bronze_day, ADR-031)
python bench/check_consistency.py data/bench_dev_results   # compare result hashes across engines (official: bench/results --write bench/results)
python bench/pg_load.py --layout silver_day --scale s --pg-layout heap   # PG load (index separately). Connection via PGHOST, PGUSER, PGPASSWORD, PGDATABASE environment variables
make bench ENGINE=postgres LAYOUT=silver_day SCALE=s ARGS="--pg-layout heap"   # first-round official run is M × Q1–Q3: --queries q1_trending_repos q2_contributor_retention q3_language_trends
python bench/make_layout_tables.py --layouts silver_hourly bronze_day --scales s m --allow-cloud   # build variant tables in one go (Athena cost, run by a person)
python bench/insert_hourly.py --scale s --allow-cloud   # fill E2 silver_hourly (Athena cost, run by a person. The empty table is bench/layouts/silver_hourly/<scale>.sql 1/4)
python bench/write_pyiceberg_tables.py --layouts silver_day_rg24 silver_day_sorted --scale s --allow-cloud   # second-round variant tables (writes to S3 and Glue, run by a person. Fetch the silver_day copy first)
python bench/inspect_files.py --layout silver_hourly --scale s --write   # record file and row group structure (fetch the copy first)
python bench/engines/duckdb_profile.py --layout silver_nopart --scale s --write   # files and rows a query actually read (one-time profile)
python bench/engines/duckdb_engine.py --layout silver_day --scale xs --data-location s3 --allow-cloud   # read directly from S3 (ADR-011 local vs S3, results duckdb_s3_*)
make report   # = layout_report.py + engine_report.py [--since <run_id>] [--until <run_id>] [--rounds r1.txt r2.txt ...]. Rebuilds the phase 5 and 6 tables and charts from the result files (--until = exclude from that run_id on, --rounds = direction confirmation, ADR-032). Verdict files are limited to the same range. Second round: --since <first run_id> --rounds r2.txt r3.txt --out bench/report/output/second_round
python bench/report/dashboard_data.py   # rebuild the JSON read by the dashboard Benchmark tab (ADR-035)
python bench/report/readme_charts.py   # rebuild the README "What I tested" charts (after dashboard_data.py; needs the fonts-nanum font)
make lint test
pip install -r requirements-dev.txt && ruff check . && ruff format --check . && pytest   # same as the CI python job (6 v1 files are excluded in pyproject.toml)
python ingestion/check_hour_sizes.py 2026-07   # check hourly file sizes and gaps for a month (no download)
```

## 9. Completion criteria per phase

Current phase: **second round of phases 5 and 6 measured (2026-12-26, ADR-033)**, results in `docs/phase5-6-second-round-results.en.md`. The first-round finish line is complete through phase 7 (2026-12-12). Phase 5 and 6 first-round results (2026-12-06): `docs/phase5-layout-results.en.md`, `docs/phase6-engine-results.en.md`. Phase 4 interpretation: `docs/phase4-repro-results.md`. Phase 1 results: `docs/spike/phase1-results.md`

| Phase | Key completion criteria |
|---|---|
| 0 Design fixed ✅ | ADR 001–015, query list fixed (ADR 016–019 added during phase 1) |
| 1 Spike ✅ | Results recorded for all 12 items of the design document §7 checklist, July data size table, silver size verdict, CACHES.md. AWS and EC2 items in `infra/terraform/spike/` |
| 2 Cloud + CI ✅ | Terraform (S3 state, scan limit and Budgets, benchmark EC2 module), import the existing EventBridge (new Lambda in phase 3, ADR-020), CI (lint, pytest, plan, OIDC) |
| 3 Pipeline migration ✅ | **Measure the Snowflake baseline first**, bronze→silver→gold, dbt tests and idempotency, daily job runs without the laptop, Streamlit works the same, Snowflake fully removed |
| 4 Benchmark harness ✅ | Query v1 frozen, configuration-driven runs, automated metadata and consistency checks, reproducibility check (EC2: 38/44, re-checked in the first phase 6 measurement, ADR-030) |
| 5 Layout experiments (both rounds ✅) | First round: E1, E2, E4, E5 × DuckDB, E1, E4 × Athena (S, M) / second round: E3, E2 row group control (`silver_day_rg24`), L (ADR-033) |
| 6 Engine comparison (both rounds ✅) | First round: DuckDB, Athena × Q1–Q7 × S, M + PG (heap, index) × Q1–Q3 × M / second round: adds L, PG on all queries at M and Q1, Q5, Q6 at L (ADR-033) |
| 7 Wrap-up | README, reproduce on a clean EC2, clean up resources |

When finishing work, list in the PR description, as a checklist, which completion criteria of the phase were met and which remain.
