# GH Archive Lakehouse Benchmark

[한국어](README.ko.md) · English

**[▶ Live dashboard (Streamlit)](https://gh-archive-lakehouse.streamlit.app/)**: the benchmark results, plus trending repos, activity trends, PR labels and a daily AI summary built by the pipeline below.

I store GitHub event data ([GH Archive](https://www.gharchive.org/)) as Apache Iceberg tables on S3,
run **the same queries on the same data** while changing only the table layout or only the query engine,
and explain **why** the results differ by looking at how the data is stored.

The project has two parts:

| | What it is | Where to read more |
|---|---|---|
| **Tested** | 5 table-layout experiments and an engine comparison (DuckDB, Athena, PostgreSQL), with a reason for each result | [What I tested](#what-i-tested) |
| **Designed** | A daily lakehouse pipeline on AWS that produces the data being measured, plus a benchmark harness built so the numbers can be trusted | [What I designed](#what-i-designed) |

## Key findings

All numbers come from report files generated from raw results. Unless marked, they are from the second round of measurements (2026-12-26): [layout report](bench/report/output/second_round/phase5_layout.md), [engine report](bench/report/output/second_round/phase6_engines.md), both in Korean. The predictions and judgment rules were [written down before measuring](bench/preregistration/2026-12-26.md); 5 of the 15 predictions missed, and [the results document](docs/phase5-6-second-round-results.en.md) lists them.
"S" = one day (3.9M rows, 117 MB), "M" = one week (27.9M rows, 795 MB), "L" = one month (118.8M rows, 3.51 GB). "Cold" = caches emptied first, "warm" = data already in memory.
Even L fits in the 16 GB of memory on the test machine as Parquet, so these results don't describe data larger than memory.

**Table layout (Iceberg on S3)**

1. **Sorting rows by `repo_id` made a one-repo lookup about 29× faster** (M, DuckDB cold: 1.56 s → 0.05 s; warm 0.28 s → 0.02 s).
   *Why:* Parquet stores the min and max of each column per row group. Unsorted, the repo falls inside the range of all 167 row groups, so nothing can be skipped. Sorted, only 7 match.
   Sorting also shrank the table from 766 MB to 415 MB, because equal values sit next to each other and compress better.
2. **Removing partitions did not make Athena slower, it made it 10× more expensive.**
   A one-day query on the week table showed no time difference (1.91 s vs 2.14 s), but scanned 26.6 MB → 262.6 MB, and Athena bills by bytes scanned.
   *Why:* every file had to be opened, and each file's `created_at` range covered the whole week, so nothing could be skipped. I attribute the unchanged time to Athena spreading the extra bytes over more servers. DuckDB, on one disk, became 2.6× slower cold.
3. **Reading 2 columns instead of 7 cut Athena's scan to exactly the size of those 2 columns.**
   116.6 MB → 13.9 MB on S: `repo_id` (13.56 MB) + `event_type` (0.38 MB) = 13.94 MB compressed. *Why:* Parquet stores each column separately.
4. **"Small files were faster" turned out to be about row groups, not files.**
   In the first round, 24 hourly files beat 1 daily file. Keeping 1 file and only splitting it into 24 row groups already made S 1.5–2.2× faster.
   *Why:* DuckDB hands work to threads by row group, and the daily file had just one, so one thread did all the reading. On M there are already 7 files to share, and the effect almost disappears.

**PostgreSQL (row storage, execution plans compared with `EXPLAIN ANALYZE`)**

5. **The same indexes helped or hurt depending on the plan the planner chose.**
   On L, a 0.48 MB BRIN index made a one-day query 5× faster (cold 110 s → 21 s). On M, the same index made it 1.8× slower warm (3.4 s → 6.1 s): the planner expected little work and dropped the parallel plan, and a single process then sorted 3.9M rows on disk.
   A B-tree made an aggregation (Q1) 6× slower on M (cold 37.5 s → 228.7 s), because the planner walked the whole index to avoid a sort and read the table in random order. On L it ignored the index, and both took 196 s.
6. **The same warm query took 3 s or 40 s, depending on which query ran just before it** (one repo, L, no index).
   It was slow every time it followed Q1 and never otherwise. Q1 writes about 6.3 GB of temporary files, and the 14.2 GB table barely fits in memory, so I believe those files push the table out of the cache. I did not measure the cache directly.
7. **Raising `work_mem` (4 MB → 256 MB) made warm queries slower** (first round, M: Q1 16.1 s → 21.9 s; the default settings were measured once, as a reference).
   *Why:* with more memory the planner stopped using parallel workers, and with the data already in memory the CPU was the bottleneck.

**Engines**

8. **Up to a week, DuckDB on one machine was fastest in 31 of 32 cells. At one month, Athena was faster on heavy queries.**
   On L cold, Athena was 1.8–3.3× faster on Q1, Q3, Q6 and Q7a (full scan: 9.1 s vs 26.6 s). DuckDB still won small lookups (Q5: 0.69 s vs 1.9 s), where Athena's fixed cost of 1–2 s per query dominates.
   *Why:* the full scan is limited by the EC2 disk (125 MB/s), and Q1 by its 4 vCPUs (cold and warm take the same time). Athena's time grew much less as the data grew.
   The one exception up to a week was a PostgreSQL B-tree finding one repo in 0.12 s, against 0.35 s for DuckDB on unsorted files.

Other results:
- **Cost break-even:** an always-on EC2 ($151/month) running DuckDB is cheaper than Athena only above a certain number of queries per hour: for a full scan, 57 on M and 13 on L. For a tiny query it takes 4,343 ([details](docs/phase6-engine-results.en.md#break-even-an-always-on-ec2-vs-athena)).
- Parsing raw JSON instead of reading the pre-flattened table made Q4 **52× (S) to 338× (M) slower** cold.
- Reading Iceberg directly from S3 instead of a local copy cost 24–40% on large scans and up to 97% on tiny ones (first round, measured once).

![Engines on L, cold median, log scale](bench/report/output/second_round/phase6_L_cold.png)

## What I tested

### Experiments

Each experiment changes **one thing**. Layout experiments fix the engine; the engine comparison fixes the table.

| ID | What changes | Baseline → variant | Query | Engines | Principle |
|---|---|---|---|---|---|
| E1 | Partitioning | `day(created_at)` partitions → no partitions | Q5 (one day) | DuckDB, Athena | Partition pruning |
| E2 | File size | 1 file per day → 24 hourly files per day, plus a control: 1 file with 24 row groups | Q1–Q3 | DuckDB | Small files, row groups |
| E3 | Row order | unsorted → sorted by `repo_id` within each day | Q6 (one repo) | DuckDB | Skipping by min/max statistics |
| E4 | Columns read | all 7 columns → 2 columns | Q7a vs Q7b | DuckDB, Athena | Columnar storage |
| E5 | Storage format | typed columns (silver) → raw JSON string (bronze) | Q4 | DuckDB | Cost of semi-structured data |
| Engines | Query engine | DuckDB (local copy), Athena (S3), PostgreSQL (heap, heap + indexes) | Q1–Q7 | all | Where each engine's time goes |

Measured in two rounds. The first (2026-12-06) covered S and M; the second (2026-12-26) repeated it and added L, E3 and the E2 control.
On L, PostgreSQL was measured only on Q1, Q5 and Q6, and layout experiments only on E4.

### Queries and data

- 7 frozen queries ([`bench/queries/v1/`](bench/queries/v1/)): trending repos (Q1), contributor retention (Q2), activity trends by event category (Q3),
  PR label usage (Q4), one day (Q5), one repo (Q6), all columns vs two columns (Q7a/Q7b).
- The Q3 query ID stays `q3_language_trends` because the SQL files and past results are frozen under that name ([ADR-034](docs/adr/034-rename-activity-trends-mart.en.md)).
- Fixed period: July 2026, UTC. S = 07-22, M = 07-20 to 07-26, L = 07-01 to 07-30.
- **Data limit:** GH Archive does not capture every GitHub event. Google [estimates](https://opensource.googleblog.com/2026/09/how-much-should-you-trust-your-oss-data.html) it has held only about half of them, or fewer, since 2025 (their estimate, not measured here), so the dashboard's counts and trends describe the collected events, not all of GitHub. The benchmark conclusions are not affected, because every engine and layout reads the same fixed data.
- Measured on one EC2 m7i.xlarge (4 vCPU, 16 GB, gp3 125 MB/s) in us-east-1, created only for the session and destroyed afterwards.

### How the measurements are kept honest

| Rule | How it is enforced |
|---|---|
| Every engine reads the same data | Benchmark tables are copied once per scale and never changed ([ADR-029](docs/adr/029-benchmark-scale-tables.en.md)) |
| Queries don't drift | SQL files are hashed in `FROZEN.json` and a test fails if one changes |
| Engines return the same answer | Row count + hash of sorted results is compared across engines. No mismatches in any cell; M Q1–Q4 also match the old Snowflake baseline |
| Results aren't cached or hand-copied | Result caches are off, results are append-only JSONL, and every table and chart is generated from them |
| Order effects are reduced | Query order is shuffled each round, engines never run at the same time, 5 cold + 5 warm runs, median reported |
| Results are reproducible | Two identical rounds are compared (5% threshold for local engines, 15% for Athena) |

**The first round failed its own reproducibility check, so I fixed the rules before the second.**
In the first round, 48 of 100 cells differed between two identical rounds by more than the threshold, and I wrote one judgment rule after seeing the results.
For the second round I merged the rules and predictions first ([ADR-033](docs/adr/033-second-round-preregistration.en.md)): three rounds, the first one a warm-up that is not used.
**18 of 184 cells failed** (about 10%). These are marked *unstable* in the reports, and from them I only draw a direction ("A is faster than B") when both judged rounds agree by at least 1.3× ([ADR-032](docs/adr/032-direction-only-conclusions.en.md)).
I can't say the warm-up fixed it: the slow first round seen in the first session did not appear in the second, and its cause is still unknown.
Details: [second-round results](docs/phase5-6-second-round-results.en.md#consistency-and-reproducibility), [first-round results](docs/phase5-layout-results.en.md#reproducibility).

### Full results

- **Second round (newest):** [analysis](docs/phase5-6-second-round-results.en.md) · generated [layout report](bench/report/output/second_round/phase5_layout.md) and [engine report](bench/report/output/second_round/phase6_engines.md) (Korean)
- First round, layout experiments: [analysis](docs/phase5-layout-results.en.md) · [generated report](bench/report/output/phase5_layout.md) (Korean)
- First round, engine comparison: [analysis](docs/phase6-engine-results.en.md) · [generated report](bench/report/output/phase6_engines.md) (Korean)
- Harness reproducibility check (phase 4): [docs/phase4-repro-results.en.md](docs/phase4-repro-results.en.md)

The analysis documents are also available in Korean. The generated reports are tables and charts with Korean labels.

## What I designed

### Architecture

```mermaid
flowchart TD
    GHA[GH Archive<br/>hourly JSON] -->|EventBridge + Lambda<br/>hourly| RAW[(S3 raw)]
    RAW --> B[bronze_events<br/>Iceberg, JSON payload]
    B -->|dbt-athena| S[silver_events<br/>silver_pr_labels]
    S -->|dbt-athena| G[gold marts]
    G --> AI[Claude insights]
    G --> EX[(S3 exports)]
    AI --> EX
    EX --> ST[Streamlit]
    S -.->|CTAS copy, frozen| BT[(benchmark tables<br/>per scale)]
    BT --> EN[DuckDB, Athena,<br/>PostgreSQL]
```

The pipeline runs every day without a laptop: MWAA Serverless at 03:30 UTC runs `dbt build`, then table maintenance, gold exports and AI insights in parallel.
When something breaks, the runbooks say what to do: [daily job failure](docs/runbooks/daily-job-failure.en.md), [restoring data from Iceberg snapshots](docs/runbooks/iceberg-restore.en.md).
Catalog: AWS Glue. Write engine: Athena. All AWS resources are in Terraform. Details: [docs/pipeline.md](docs/pipeline.md).

The pipeline's output on the [live dashboard](https://gh-archive-lakehouse.streamlit.app/) (screenshots show data through 2026-12-24):

[![Daily event count for each of the 9 event categories](docs/screenshots/dashboard_activity.png)](https://gh-archive-lakehouse.streamlit.app/)

<details>
<summary>More screenshots: trending repos, PR labels</summary>

![Top 20 trending repos by 7-day rolling contributors](docs/screenshots/dashboard_trending.png)

![Top 20 PR labels by number of labeled PRs](docs/screenshots/dashboard_labels.png)

</details>

### Key design decisions

Each decision has an ADR with the alternatives I rejected ([docs/adr/](docs/adr/README.md), 33 records).

| Decision | Why | ADR |
|---|---|---|
| Athena as the write engine, Glue as the catalog | Most mature dbt + Iceberg support at the time, compaction and snapshot cleanup in SQL, Glue readable by every engine. Fewer new tools to learn at once | [001](docs/adr/001-write-engine-athena.en.md) |
| bronze (raw JSON) + silver (typed columns only) | Keep raw data replayable, keep silver small and benchmark-focused; makes E5 possible | [004](docs/adr/004-schema-bronze-silver.en.md), [006](docs/adr/006-silver-schema-and-partition.en.md) |
| Partition by `day(created_at)`, no sort, 7-day snapshots | Matches daily incremental loads; a sorted copy was tested only in the benchmark (E3) | [006](docs/adr/006-silver-schema-and-partition.en.md), [007](docs/adr/007-sort-compaction-snapshots.en.md) |
| Incremental = delete a date range, then append | Re-running a day gives the same result | [022](docs/adr/022-dbt-athena-incremental.en.md) |
| MWAA Serverless in a private VPC with a NAT instance | Runs without my laptop. A NAT instance (\~$7/month) instead of a NAT gateway (\~$33/month + data) | [003](docs/adr/003-transform-orchestration-mwaa-serverless.en.md), [024](docs/adr/024-daily-workflow.en.md) |
| Official measurements only on a short-lived EC2 | Laptop numbers are not comparable; the instance exists only while measuring | [017](docs/adr/017-benchmark-environment-ec2.en.md) |
| Frozen per-scale benchmark tables | Daily pipeline changes can't affect results | [029](docs/adr/029-benchmark-scale-tables.en.md) |
| One PostgreSQL configuration sized to the server | No per-query tuning; default settings measured separately | [028](docs/adr/028-phase4-pg-settings-and-reproducibility.en.md), [030](docs/adr/030-reproducibility-and-pg-settings-revisited.en.md) |
| Snowflake measured once as a baseline, then removed | "Before and after" reference, no ongoing cost | [008](docs/adr/008-engine-scope.en.md), [027](docs/adr/027-remove-snowflake.en.md) |

The full design is in [docs/phase0-design.en.md](docs/phase0-design.en.md).

## How I built this

I made the design decisions (each one is an ADR with the alternatives I rejected) and reviewed every pull request, about 50 so far.
The code was written with a coding agent (Claude Code) under the rules in [CLAUDE.md](CLAUDE.en.md) (English translation): simple, readable code, one purpose per pull request,
and every line explainable by me as the reviewer. Commands that cost money (`terraform apply`, Athena benchmark runs, deployments) are run by me by default. For the second round I approved the agent running them: creating the tables, running the measurement session and deleting the server.

## Reproduce

Requirements: Python 3.12, an AWS account, Terraform.

```bash
pip install -r requirements-dev.txt
make lint test                                        # same checks as CI

# Development on a laptop (S scale)
make fetch LAYOUT=silver_day SCALE=s                  # download the frozen table
make bench ENGINE=duckdb LAYOUT=silver_day SCALE=s    # results go to data/bench_dev_results/
make bench ENGINE=athena LAYOUT=silver_day SCALE=s ARGS=--allow-cloud   # costs money

# Rebuild every table and chart from the committed results
make report ARGS="--until 20261206T061858Z --rounds bench/results/ec2_session_20261206/r1.txt bench/results/ec2_session_20261206/r2.txt bench/results/ec2_session_20261206/r3.txt"   # first round
make report ARGS="--since 20261225T140343Z --rounds bench/results/ec2_session_20261225/r2.txt bench/results/ec2_session_20261225/r3.txt --out bench/report/output/second_round"   # second round
```

The first-round EC2 session (setup, two rounds, evidence collection) is in [bench/ec2/README.en.md as of the first round](https://github.com/jiminRolandSong/gh-archive-lakehouse/blob/ffd386d/bench/ec2/README.en.md). It took about 5 hours and cost about $2. The current [bench/ec2/README.en.md](bench/ec2/README.en.md) describes the second round, whose three rounds took about 11 hours. A reproduction on a clean EC2 (setup + one round) gave the same answers and conclusions: [docs/phase7-reproduction.en.md](docs/phase7-reproduction.en.md).

**Running the pipeline costs about $10 a month** (Cost Explorer, 2026-12-07–10 average $0.32 a day). The NAT instance (t4g.nano) and its public IPv4 address are about 70% ($0.10 + $0.12 a day), followed by S3 $0.06, the NAT's 8 GB disk $0.02, Athena $0.01 and MWAA Serverless $0.006. Lambda and CloudWatch did not show up on the bill. Benchmark measurements are one-off costs on top of that: about $2 for the first-round session and about $0.3 for the reproduction.

## Repository map

```
ingestion/        Lambda that uploads hourly GH Archive files to S3
models/           dbt models: bronze, silver, gold
orchestration/    MWAA Serverless daily workflow
bench/            queries, engine runners, layout tables, results, reports
infra/terraform/  all AWS resources
docs/             design, ADRs, results
```

The previous version (Snowflake + Airflow on a laptop) stays unchanged in [gh-archive-dbt](https://github.com/jiminRolandSong/gh-archive-dbt).
