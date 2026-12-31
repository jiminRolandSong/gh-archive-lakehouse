# Phase 0 design: GH Archive lakehouse and query engine benchmark

[한국어](phase0-design.md) · English

> This is a translation of the Korean original; if the two differ, the Korean version is the source.
>
> Status: **Phase 0 decisions done (2026-11-16), external review applied (ADR-015), phase 1 spike done (2026-11-28: ADR-016 fixed period July and Q4 definition, ADR-017 official measurements on EC2, ADR-018 spike Terraform, ADR-019 new repository, ADR-003 MWAA + NAT instance approved, ADR-007 partition replacement, ADR-013 E3 method, ADR-015 silver size verdict).** Phase 2 done (ADR-020 Terraform baseline). Phase 3 done (ADR-021–027). Phase 4 done (ADR-028 PG settings and reproducibility thresholds, ADR-029 per-scale frozen tables, ADR-030 handling of reproducibility results and 5 cold runs). First-round phase 5 and 6 measurements done (2026-12-06 EC2 session, ADR-031 variant tables and E5 query location, ADR-032 direction-confirmed rule). Phase 7 done, which completes the first-round finish line (2026-12-12, clean-EC2 reproduction in `docs/phase7-reproduction.en.md`). Second-round phase 5 and 6 measurements done (2026-12-26, ADR-033, results in `docs/phase5-6-second-round-results.en.md`). The only open decisions are the "small open decisions" in §8.
> Detailed reasons for each decision are in `docs/adr/`. This document is the overall picture and a summary of "why it was done this way". Spike progress: `docs/spike/phase1-results.md` (Korean).

---

## 0. The project in one line

**Measure the same GH Archive data with the same queries while changing only how the Iceberg tables are stored and which query engine runs them, and explain the differences through storage structure.**

- Numbers measured: **run time, bytes read, cost per query**
- Experiments are split into two kinds and never mixed.
  - **Layout experiments** (engine fixed, only the storage changes): controlled experiments. The center of the root-cause analysis.
  - **Engine comparison** (table fixed, only the engine changes): each engine runs in a different place and is billed differently, so it is a context comparison with the conditions written in the table.

---

## 1. Decision summary

| # | Decision | Reason in one line | ADR |
|---|---|---|---|
| 1 | Write engine = **Athena**, catalog = **Glue**, compaction = Athena `OPTIMIZE` (removed from the daily job 2026-11-29, ADR-024) | First time with Iceberg, so reduce uncertain tools. dbt-athena was the most mature and the cost is negligible | 001 |
| 2 | Ingestion = **EventBridge → Lambda → S3** (separated from Airflow) | Ingestion doesn't stop when the laptop is off. Transformations can run late and catch up | 002 |
| 3 | Transform orchestration = **MWAA Serverless + private VPC + NAT instance** (approved by the spike; GitHub Actions if the NAT path check fails in phase 3), dbt **once a day** | Keep Airflow inside AWS. The default network can't reach Athena and Glue, and insights need the internet, so a NAT instance (about $7/month). The dashboard is daily, so hourly runs are unnecessary | 003, 015 |
| 4 | Layers = **bronze + silver + gold (existing marts)** | Keeps the raw data, and the "JSON vs typed columns" experiment comes for free | 004 |
| 5 | Query sources = **4 existing marts + 3 mechanism queries** | Tell the story with real dashboard queries, and prove causes separately with mechanism queries | 005, 014 |
| 6 | silver = **silver_events + silver_pr_labels**, only the columns the queries use. event_id is a string | Columns that aren't used aren't included. The label list becomes a separate flat table | 006 |
| 7 | Partition = **`day(created_at)`** | Every query filters by date. Incremental merges touch only the last 1–2 days | 006 |
| 8 | Sort = **none** (only as an experiment variable) | Athena's sort support was uncertain. Decide after measuring whether to make it the default | 007 |
| 9 | Compaction = **daily, yesterday's partition only** (removed 2026-11-29: each partition already has 1 file, ADR-024) / snapshots = **kept 7 days** | Simple rule. 7 days allows recovery from a bad dbt run | 007 |
| 10 | Engines = **DuckDB + Athena + PostgreSQL (heap / index versions)** + **Snowflake native baseline (Q1–Q4)**. No Trino; Snowflake reading Iceberg was not done (Snowflake removed, ADR-027) | PG indexes (BRIN, B-tree) = "how far can row storage keep up" (the DBRE story). Snowflake baseline = "before and after the move" | 008, 015 |
| 11 | Scales = **XS (1 hour) / S (1 day) / M (7 days) / L (30 days)**, period = **fixed to July 2026** (changed from October), all 3 engines at 4 scales | A fixed past period for reproducibility. L is needed to see monthly cohorts and scaling. GH Archive collection was unstable after mid-August | 009, 016 |
| 12 | Measurement = **5 cold (originally 3, ADR-030) + 5 warm (excluding 1 warm-up), median**, shuffled query order, result cache always off | Measuring only warm runs would unfairly favor laptop engines | 010, 030 |
| 13 | Data location = **DuckDB and PG read a local disk copy on the benchmark EC2, Athena reads S3** + one DuckDB "local vs S3" comparison (within the region) | Avoid measuring the network instead of the engine, and give the network share as a number | 011, 017 |
| 14 | DuckDB and PG cost = **the actual price of the EC2 used for measuring (m7i.xlarge) × run time** | Writing $0 can't answer "why not just run everything locally". An actual price, not a conversion | 012, 017 |
| 15 | Experiments = **E1–E5** (E6 snapshot accumulation excluded) | E1–E5 cover all the core principles. E6 needs too much waiting | 013 |
| 16 | Split into **first-round / second-round finish lines** | At 5–8 hours a week the full scope is long. The first round alone should make a complete portfolio | 015 |
| 17 | Alternatives decided in advance in case silver is too small (scale experiments on bronze / longer period / write up bytes scanned and cost instead) | With 7 columns, even 30 days may be 1–2 GB. If all engines are similarly fast there is no difference to explain | 015 |
| 18 | Q4 = per label, **"number of PRs with the label"** (`count(distinct repo_id, pr_number)`), daily Top 20. Keep expanding `payload.labels` | `payload.labels` is the PR's full current label set, so the old `count(*)` double-counted. Keeping the array expansion preserves E5 | 016 |
| 19 | **Development on the laptop (XS, S), official measurements on EC2 m7i.xlarge On-Demand** (us-east-1, created only for measuring and destroyed afterwards, with scheduled auto-shutdown) | Linux allows making a cold state, and there's no laptop noise (heat, background work, mixed cores). Whole first round estimated at about $10–15 | 017 |
| 20 | The phase 1 AWS spike uses **temporary Terraform in `infra/terraform/spike/`**, destroyed at the end | Resolves the conflict between "Terraform only" and "Terraform comes in phase 2" | 018 |
| 21 | The upgrade happens in a **new repository `gh-archive-lakehouse`**. v1 `gh-archive-dbt` stays as is; only the needed files were copied over unchanged to start | v1 remains as "before", and the new history holds only this project's changes. AWS resources are shared, so the new Lambda is deployed after the baseline measurement | 019 |

---

## 2. Architecture

```
GH Archive (hourly .json.gz)
   │  EventBridge (hourly) → Lambda: only downloads the file and uploads it to S3
   ▼
S3 raw/year=/month=/day=/hour=/*.json.gz        ← existing path kept
   │  Athena external table
   ▼
bronze_events (Iceberg)         payload = JSON string as is
   │  dbt-athena
   ▼
silver_events (Iceberg, day partitions)      silver_pr_labels (Iceberg, 1 label = 1 row)
   │  dbt-athena
   ▼
gold: 4 existing marts (trending, retention, activity_trends, label_usage) + daily_insights. Only the last 90 days are computed (ADR-023)
   │
   ▼
Streamlit + Claude insights (no new features, only the data source connection changes)

Catalog: AWS Glue
Orchestration: MWAA Serverless (private VPC + NAT instance, ADR-003)
  - Once a day: dbt build (incremental) → VACUUM (7 days), gold exports and Claude insights in parallel (ADR-024~026)
Benchmark: bench/ → DuckDB (local copy on EC2), Athena (S3), PostgreSQL (loaded on EC2, heap / index)
  - Official measurement environment: EC2 m7i.xlarge (created only for measuring), development on the laptop (ADR-017)
Baseline: Snowflake native tables (measured once before removal)
```

---

## 3. What changes from the current structure (based on the code)

> Work happens in the new repository `gh-archive-lakehouse` (ADR-019). "Current" below is the state of the v1 repository `gh-archive-dbt` (commit `f60c448`); the first commit of the new repository copied these files unchanged.

| Area | Current | After |
|---|---|---|
| Ingestion trigger | Local Airflow DAG invokes Lambda (EventBridge rule is off) | Enable the EventBridge rule |
| Lambda | S3 upload + Snowflake `COPY INTO` | **S3 upload only** (`copy_into_snowflake` removed) |
| S3 raw path | `raw/year=/month=/day=/hour=/` | Kept |
| Storage | Snowflake RAW.raw_events | Iceberg bronze / silver / gold |
| dbt | dbt-snowflake, `payload:...::` VARIANT syntax, `lateral flatten`, `qualify`, `cluster_by` | dbt-athena, rewritten with Athena JSON functions and `UNNEST`. `int_pr_labels` promoted to the `silver_pr_labels` table. `mart_label_usage` changed to the new Q4 definition (ADR-016) |
| Orchestration | Local docker compose Airflow, hourly, Snowflake profile written inside the DAG | MWAA Serverless (YAML DAG, private VPC + NAT instance), **once a day**. GitHub Actions if the NAT path check fails. Local Airflow only for development and backfills |
| Snowflake experiment code | `analyses/snowlake_setup/` (Stream/Task) | Not brought into the new repository |
| Repository | `gh-archive-dbt` (v1) | `gh-archive-lakehouse` (new repository). Consider archiving v1 after the baseline measurement |
| Streamlit | Snowflake connection | Reads the JSON the daily job exports to S3 (ADR-026) |
| Infrastructure | Created by hand | Terraform (S3, Glue, Athena workgroup, Lambda, EventBridge, IAM, Budgets, benchmark EC2) |
| CI | None | GitHub Actions (lint, pytest, dbt build at XS scale) |
| Benchmark | None | New `bench/` |

---

## 4. Table design

### bronze_events
- Common columns (event_id, event_type, created_at, actor, repo) + `payload` JSON string
- Keeps the raw data; the "JSON" side of experiment E5

### silver_events (`day(created_at)` partitions, no sort)
| Column | Type |
|---|---|
| event_id | string |
| event_type | string |
| created_at | timestamp |
| actor_id | bigint |
| actor_login | string |
| repo_id | bigint |
| repo_name | string |

### silver_pr_labels (`day(created_at)` partitions, ADR-022)
| Column | Type |
|---|---|
| event_id, created_at, repo_id, repo_name, actor_id | Same as silver_events |
| pr_number | int |
| label_name, label_color | string |

- Source: expand `payload.labels` of `PullRequestEvent` rows with `action = 'labeled'`. `payload.labels` is the PR's full label set at that moment (ADR-016).

### Maintenance
- Daily: `VACUUM` (snapshots kept 7 days). `OPTIMIZE` was removed on 2026-11-29 because there was nothing to merge (ADR-024)
- Target file size: Iceberg default 512 MB (adjust after measuring)

---

## 5. Benchmark design

### Engines
| Engine | Data location | Cost calculation |
|---|---|---|
| DuckDB | Local disk copy on EC2 (+ one comparison reading S3 directly) | run seconds × m7i.xlarge hourly price / 3600 |
| Athena | S3 | TB scanned × $5, 10 MB minimum per query |
| PostgreSQL (heap) | Loaded into a plain PostgreSQL table on the EC2, no indexes | Same as above |
| PostgreSQL (index) | Same table + `created_at` BRIN, `repo_id` B-tree. Index build time and size are also recorded | Same as above |
| Snowflake (baseline) | Existing native tables. **Q1–Q4 only, once before removal**. Shown as "previous architecture", separate from the engine comparison table | X-Small credits × run time (60 s minimum billing) |

> A PG BRIN records the value range per block range and skips ranges, the same principle as Iceberg's per-file min/max statistics. "How far can row storage keep up with the same trick" is compared side by side with E1 and E3.

### Query set v1 (7 queries)
| # | Query | Mainly used for |
|---|---|---|
| Q1 | trending_repos: daily per-repo totals → 7-day moving sum → Top 100 (rank = distinct contributors, ADR-021) | Engine comparison, E2 |
| Q2 | contributor_retention: first-activity-day cohort → retention 0–6 days later (the mart uses monthly cohorts, ADR-021) | Engine comparison, E2 |
| Q3 | activity trends (by event category): daily totals per category → change from the previous day (the mart compares with 7 days earlier, ADR-021) | Engine comparison, E2 |
| Q4 | label_usage: per PR label, "number of PRs with the label", daily Top 20 (ADR-016) | Engine comparison, **E5** (bronze vs silver) |
| Q5 | One specific day | **E1** (partition pruning) |
| Q6 | One specific repository | **E3** (sorting and min/max statistics) |
| Q7 | `SELECT *` vs only the needed columns | **E4** (columnar storage) |

The Q3 query ID stays `q3_language_trends`: the SQL files and past results are frozen under that name (only the mart was renamed, ADR-034).

### Layout experiments (fixed engine: DuckDB; E1 and E4 also on Athena)
| ID | Comparison | What it shows |
|---|---|---|
| E1 | No partitions vs `day` | With a date filter, files for other dates are not opened |
| E2 | Variant table written in small hourly pieces vs after compaction | Even with the same amount of data, many files are slow (dbt runs once a day, so small files don't appear naturally; a variant table is built separately). Second round: `silver_day_rg24`, which only raises the row group count, separates the effects of file count and row group count (ADR-033) |
| E3 | No sort vs sorted by `repo_id` | Sorting lets a single-repo lookup skip files |
| E4 | `SELECT *` vs only the needed columns | Columnar storage doesn't read unused columns |
| E5 | bronze JSON vs silver columns | JSON parsing and array expansion are expensive |

### Data scales (fixed to July 2026, ADR-016)
| Scale | Range (UTC) |
|---|---|
| XS | 2026-07-22 14:00 hour |
| S | 2026-07-22 |
| M | 2026-07-20 – 07-26 |
| L | 2026-07-01 – 07-30 (two hours, 07-16 22:00 and 23:00, are small) |

By the second round, all 3 engines are measured at all 4 scales (first-round scope in §6). If PG loading takes unrealistically long, stop and record that as a result.

**Risk that silver is too small:** measured S (07-22) silver 78.5 MB, bronze 348 MB → estimated silver M about 550 MB / L about 2.4 GB, bronze M about 2.4 GB / L about 10.4 GB. Criterion ① (much smaller than memory) is met. **② Result (2026-11-28): not too small.** Measured M silver 545 MB (27.8M rows), bronze 2,431 MB. On draft Q1–Q3, DuckDB warm 1.6–2.9 s vs PostgreSQL warm 9.8–61.3 s, a difference far larger than measurement error (ADR-015 §5). The alternatives are not used.
- Criterion: "too small" if silver L is much smaller than laptop memory and the time differences between engines at M are at the level of measurement error
- Alternatives (one or a combination): ① run the scale experiments on bronze ② extend the fixed period to several months ③ center the results on **bytes scanned and cost differences** instead of time

**Transfer cost:** the benchmark EC2 is in the same region as S3, so transferring the local copy costs $0. This is recorded in the results (ADR-017).

**Event mix:** in July 2026 PushEvent is 93.7% and WatchEvent (stars) is about 1,300 a day (probably an effect of reduced upstream collection). The Q1 rank was changed from stars to the 7-day sum of distinct contributors (ADR-021).

### Measurement rules
- 5 cold (3 up to the 2026-12-05 results, ADR-030), 5 warm (excluding 1 warm-up), **median** + min and max
- Query order is shuffled each round, and engines never run at the same time
- **The result cache is always off**
- Metrics collected: client-side run time, engine-reported run time, bytes scanned, files scanned and skipped (only where the engine reports it)
- If results differ across engines (row count + hash of sorted results), that measurement is invalid
- Recorded automatically with every result: engine and version, hardware, data location, Iceberg snapshot ID, layout ID, scale, cold/warm, repetition number, git SHA
- Result files (`bench/results/*.jsonl`) are append-only and never edited. Tables and charts are made only from these files

---

## 6. Completion criteria per phase (Definition of Done)

> No dates are written. Each phase must meet all its criteria before moving on.

### First-round / second-round finish lines (ADR-015)
| | First round (a complete portfolio on its own) | Second-round extension |
|---|---|---|
| Pipeline | Phase 3 done | — |
| Layout experiments | E1, E2, E4, E5 × DuckDB, E1, E4 × Athena (S, M) (ADR-013, 028) | E3, E2 row group control (`silver_day_rg24`, ADR-033), L scale |
| Engine comparison | DuckDB, Athena × Q1–Q7 × S, M + **PG (heap, index) × Q1–Q3 × M** | PG all queries (only Q1, Q5, Q6 at L, ADR-033), L scale |
| Baseline | **Snowflake native × Q1–Q4** (before removal) | ~~Comparison with Snowflake reading Iceberg directly~~ not done (Snowflake removed 2026-11-29, ADR-027) |
| Documents | First README (numbers, root-cause analysis, cost) | Add second-round results |

- Why PG is included narrowly in the first round: it is the comparison closest to the target role (DBRE), so pushing it to the second round would weaken the first-round result.
- If silver is judged too small (§5), adjust the first-round scale range to the chosen alternative.

### Phase 0: Design fixed ✅
- [x] Decision questions resolved and ADR 001–015 written (015 = external review applied)
- [x] Query set v1 list fixed (SQL written in phase 4)
- [x] CLAUDE.md updated

### Phase 1: Spike (check uncertain things first) ✅
- [x] "works / doesn't work / alternative" recorded for every item in the §7 checklist (#9 Glue integration was optional and skipped)
- [x] Real size table for GH Archive July 2026 (hourly and daily gz sizes, S and M row counts, event type distribution, Parquet sizes)
- [x] `bench/CACHES.md`: per-engine caches and how to make a cold state (only what was actually verified)
- [x] Judge "too small" from the expected silver S, M, L sizes and choose an alternative if needed (§5) → not too small, no alternative needed
- [x] Update ADR status from the results (003 approved, 007, 013, 015 revised)
- [x] Respond to incomplete October data: period changed to July, S/M/XS/L dates fixed, Q4 definition changed (ADR-016)
- [x] Measurement environment decided: laptop for development / EC2 for official measurements (ADR-017), spike Terraform (ADR-018)
- [x] New repository `gh-archive-lakehouse` started: copy v1 files → design document, ADRs, CLAUDE.md → spike tools and results (ADR-019)
- [x] Write `infra/terraform/spike/` → person runs apply → check AWS items (#1–3, 6, 7, 12) and EC2 items (#10, #11) → destroy

### Phase 2: Cloud foundation + CI ✅
- [x] Terraform state: S3 bucket + native locking (`use_lockfile`), created once with `infra/terraform/bootstrap/` (ADR-020)
- [x] Terraform: S3 (import the raw bucket, new lake bucket), Glue DB, Athena workgroup (**per-query scan limit**), IAM (least privilege), AWS Budgets alert ($20/month)
- [x] Benchmark EC2 module (m7i.xlarge, gp3 50 GB, auto-shutdown user data). Not created normally, applied only for measuring (ADR-017). The `create_bench_ec2` switch in `infra/terraform/main/`
- [x] Move reusable parts (EC2, network, user data) out of `infra/terraform/spike/` and delete `spike/` (ADR-018)
- [x] Import the existing EventBridge schedule into Terraform (kept off; turning it on is phase 3). The existing Lambda is not imported because its secrets would end up in state; phase 3 creates a new Lambda without Snowflake code in Terraform (ADR-020). Scheduler schedule `gh-archive-hourly`, `infra/terraform/main/ingest_schedule.tf`
- [x] GitHub Actions: ruff, sqlfluff, pytest, `terraform fmt`/`validate`/`plan`. AWS access through OIDC (plan read-only, `-lock=false`, ADR-020 §5). v1 dbt models use Snowflake syntax, so they are excluded from sqlfluff until the phase 3 rewrite
- [x] `apply`/`destroy` are run by hand by a person

### Phase 3: Pipeline migration
- [x] **Before removing Snowflake**, Q1–Q4 baseline measured on native tables (saved in `bench/results/`, engine=snowflake_native) (2026-11-28, PR #6)
  - Snowflake had no July data (only June 15–30). July M was loaded once from the v1 stage into a separate table and then measured (phase 1 spike decision #4)
- [x] Snowflake code removed from the Lambda, hourly loads to S3 via EventBridge (2026-11-28, new Lambda `gh-archive-raw-ingest`, ADR-002 revised)
- [x] Athena external table → bronze → silver_events / silver_pr_labels → 4 gold marts (2026-11-28, ADR-022, 023. Full July backfill, gold for the last 90 days)
- [x] dbt tests pass (unique, not_null, accepted_values, row-count reconciliation against raw) (2026-11-28, 30 tests. repo_id null is a source problem, so warn)
- [x] Processing the same time range twice creates no duplicates (idempotency test) (2026-11-28: re-running 07-22 gives the same row count, 0 delete files, ADR-022)
- [x] Orchestration: daily dbt build → VACUUM → insights runs without the laptop (2026-11-29, MWAA Serverless `gh-archive-daily`, OPTIMIZE dropped, ADR-024, 025)
- [x] The existing Streamlit screens work the same on the new source (no new features. Label screen numbers changed because of the Q4 definition fix) (2026-11-29, S3 export files, generate button removed, ADR-026)
- [x] All Snowflake code and dependencies removed (in the new repository) (2026-11-29, ADR-027. Baseline measurement code and results kept for the record)
- [x] After deploying the new Lambda, mark the archive date in the v1 repository README (ADR-019) — marked archived on 2026-11-29 (gh-archive-dbt PR #1)
- [x] Confirm that July 2026 raw data is complete in S3 (backfill if needed) (2026-11-28: all of July loaded into bronze, M row count matches the spike)

### Phase 4: Benchmark harness ✅
- [x] Per-scale frozen tables XS, S, M (`gh_archive_bench_silver_day_<scale>`, ADR-029)
- [x] 7 query v1 SQL files written and frozen (`bench/queries/v1/`, per-engine dialects) (2026-11-29, `FROZEN.json`, ADR-014. M Q1–Q4 have the same hash as the Snowflake baseline)
- [x] Runs in the form `make bench ENGINE=duckdb LAYOUT=silver_day SCALE=M`
- [x] Cold/warm, repetitions and order shuffling controlled by a configuration file
- [x] Result metadata recorded automatically, cross-engine consistency check automated
- [x] Median difference between two runs with the same settings within the threshold (local 5%, Athena 15%, short-query exception, ADR-028). **Checked on EC2** — run of 2026-12-05: 38 of 44 cells passed (PG 12/12, DuckDB 14/16, Athena 12/16, `docs/phase4-repro-results.md`). Supplemented with 5 cold runs and re-checked in the first phase 6 measurement (ADR-030)
- [x] On the laptop, check only function and consistency at XS and S, and don't keep laptop results in `bench/results/`

### Phase 5: Layout experiments (first round: E1, E2, E4, E5 / second round: E3) — both rounds ✅
- [x] Build variant tables (no partitions, written in small hourly pieces, second round: sorted by repo_id) — first round done (ADR-031), sorting and the row group control done in the second round (2026-12-26, ADR-033)
- [x] Result table and chart per experiment (`bench/report/output/phase5_layout.md`)
- [x] One paragraph of root-cause analysis per experiment + evidence (execution plans, bytes scanned, file counts)
- [x] Results that differ from expectations are collected in their own section, not hidden

### Phase 6: Engine comparison — both rounds ✅
- [x] First round: DuckDB, Athena × Q1–Q7 × S, M, PG (heap, index) × Q1–Q3 × M / second round: all engines × all queries × XS–L — first round done (2026-12-06). Second round done (2026-12-26) in the scope narrowed by ADR-033: DuckDB and Athena on all queries at S, M and L; PG on all queries at M and on Q1, Q5 and Q6 at L. XS was not part of the official measurements
- [x] Consistency passes (including the Snowflake baseline)
- [x] Measure the first EC2 session in two rounds to re-check reproducibility (5 cold runs, ADR-030). Cells that fail again are marked "unstable"
- [x] PG defaults × Q1–Q3 × heap, index × M + EXPLAIN per query ("cases where settings changed the execution plan", ADR-030)
- [x] Show the network share with the DuckDB "local vs S3" comparison
- [x] Per-engine table of time, bytes scanned and cost per query (with condition columns: hardware, data location, cost basis, transfer cost). Break-even table against an always-on EC2 added
- [x] Record PG load time and disk usage, index build time and size
- [x] PG heap vs index vs Iceberg: write up how BRIN and Iceberg min/max statistics share a principle
- [x] Summarize the trade-offs of "which engine for which situation"

### Phase 7: Wrap-up
- [x] README: architecture diagram, key numbers table, trade-offs, monthly cost (operations / experiments) — PRs #47–#52, monthly operating cost about $10 (Cost Explorer, 2026-12-12)
- [x] Reproduce the benchmark on a clean EC2 using only the README (2026-12-06, setup + one round, 0 invalid, `docs/phase7-reproduction.en.md`)
- [x] Clean up experiment cloud resources, check for remaining charges — benchmark EC2 deletion confirmed (2026-12-06), only daily-job charges since 2026-12-07 (Cost Explorer, 2026-12-12)

---

## 7. What to check in the phase 1 spike

> Results are recorded in `docs/spike/phase1-results.md` (Korean).

| # | Item to check | Alternative if it fails | Related ADR |
|---|---|---|---|
| 1 | MWAA Serverless: do dbt-core + dbt-athena fit within the 250 MB code limit | Scheduled GitHub Actions | 003 |
| 2 | MWAA Serverless: can it call Athena, Glue and S3 without internet | Same | 003 |
| 3 | MWAA Serverless: does it run without `dbt deps` with dbt_utils included in advance | Same | 003 |
| 4 | Snowflake account status (paid / trial) and whether July 2026 data is complete in Snowflake | Measure the baseline at S scale with only the dates available | 015, 016 |
| 5 | PR label location: `payload.labels` or `payload.pull_request.labels` | Fix the model path | 006, 016 |
| 6 | Does Athena MERGE create delete files (merge-on-read), and does OPTIMIZE clean them up | Revisit the compaction schedule | 007 |
| 7 | Does Athena CTAS `ORDER BY` narrow the per-file repo_id ranges | Sort with DuckDB → write with PyIceberg | 013 |
| 8 | **Local copy approach**: Iceberg metadata holds absolute S3 paths, so copying only the files breaks the paths. Check which works: mirroring to a local MinIO with the same bucket name and pointing DuckDB's S3 endpoint at MinIO, or DuckDB's option that allows moved paths | Look for another approach | 011 |
| 9 | Can DuckDB read silver through the Glue catalog or a metadata file path (Glue integration is documented as experimental) | Point directly at the metadata file path | 011 |
| 10 | How to load PostgreSQL (export with DuckDB then COPY, etc.), S-scale load time, index build time (**times on EC2**) | Change the load tool | 008, 009, 015, 017 |
| 11 | How to make a cold state for each engine and how to turn off result caches (**on EC2 Linux**) | — | 010, 017 |
| 12 | Missing July 2026 raw files (GH Archive and S3 both 744/744 ✅) | Backfill | 009, 016 |

---

## 8. Small open decisions (decided in the relevant phase)

| Item | When to decide |
|---|---|
| ~~How Streamlit reads gold (query Athena directly vs another way)~~ | ✅ Decided: reads only the JSON the daily job exports to S3 (ADR-026) |
| ~~Lambda region (currently us-east-1, move to Seoul or not)~~ | ✅ Decided: stay in us-east-1 (ADR-020) |
| ~~silver_pr_labels partitioning (monthly vs none)~~ | ✅ Decided: day(created_at), so replacing a date range creates no delete files (ADR-022) |
| ~~Instance used as the cost basis for laptop engines~~ | ✅ Decided: actual price of the benchmark EC2 m7i.xlarge (ADR-017) |
| ~~Q1 rank basis (keep stars vs all events or distinct contributors)~~ | ✅ Decided: 7-day sum of distinct contributors (ADR-021) |
| ~~Reproducibility threshold (median difference within what %)~~ | ✅ Decided: local 5% / Athena 15%; short queries pass if the difference is 0.05 s / 0.5 s or less. Hashes, row counts and bytes scanned must be identical (ADR-028) |
| ~~PG stop threshold at the L scale (load time, disk)~~ | ✅ Decided: drop PG L if loading a schema takes over 60 minutes or the disk runs out; 10 minutes per query (`bench/preregistration/2026-12-26.md`, ADR-033 Decision 8). Measured at M: COPY 53.7 s, heap 3.28 GB → estimated L about 4 min and 14 GB |
| ~~PG settings (defaults vs tuned)~~ | ✅ Decided: one configuration sized to the server (`shared_buffers` 4 GB, `work_mem` 256 MB, etc.), no per-query tuning. Defaults measured once for Q1 only, for the record (ADR-028). Follow-up: the defaults were faster on Q1 (serial sort vs parallel sort), so phase 6 also measures the defaults for Q1–Q3 × heap, index (ADR-030) |
| ~~Alternative if silver is "too small"~~ | ✅ Decided: not too small, no alternative needed (ADR-015 §5) |
