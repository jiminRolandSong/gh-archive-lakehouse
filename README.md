# GH Archive Lakehouse Benchmark

[한국어](README.ko.md) · English

**[▶ Live dashboard (Streamlit)](https://gh-archive-lakehouse.streamlit.app/)**: the benchmark results, plus trending repos, activity trends, PR labels and a daily AI summary built by the pipeline below.

**[▶ Pipeline status (Grafana)](https://orangehallway460.grafana.net/public-dashboards/90d7bd45134f47558155680965465582)** · **[GitHub activity (Grafana)](https://orangehallway460.grafana.net/public-dashboards/06962970609341a39a62776dbca93313)**: public, no login needed.

I store GitHub event data ([GH Archive](https://www.gharchive.org/)) as Apache Iceberg tables on S3,
run **the same queries on the same data** while changing only the table layout or only the query engine,
and explain **why** the results differ by looking at how the data is stored.

The project has two parts:

| | What it is | Where to read more |
|---|---|---|
| **Tested** | 5 table-layout experiments and an engine comparison (DuckDB, Athena, PostgreSQL), with a reason for each result | [What I tested](#what-i-tested) |
| **Designed** | A daily lakehouse pipeline on AWS that produces the data being measured, plus a benchmark harness built so the numbers can be trusted | [What I designed](#what-i-designed) |

## Key findings

**How to read the numbers**

| Name | Data | Rows | Parquet size |
|---|---|---|---|
| S | one day | 3.9M | 117 MB |
| M | one week | 27.9M | 795 MB |
| L | one month | 118.8M | 3.51 GB |

- **Cold** = caches emptied first. **Warm** = data already in memory.
- Unless marked, numbers are from the second round (2026-12-26). They come from reports generated from the raw results: [layout report](bench/report/output/second_round/phase5_layout.md), [engine report](bench/report/output/second_round/phase6_engines.md) (both in Korean).
- I [wrote down the predictions and rules before measuring](bench/preregistration/2026-12-26.md). 5 of the 15 predictions missed, and [the results document](docs/phase5-6-second-round-results.en.md) lists them.
- **Limit:** even L fits in the test machine's 16 GB of memory, so these results don't describe data larger than memory.

**Table layout (Iceberg on S3)**

1. **Sorting rows by `repo_id` made a one-repo lookup about 29× faster** (M, DuckDB cold: 1.56 s → 0.05 s; warm 0.28 s → 0.02 s).
   - *Why:* Parquet stores the min and max of each column per row group. Unsorted, the repo falls inside the range of all 167 row groups, so nothing can be skipped. Sorted, only 7 match.
   - Sorting also shrank the table from 766 MB to 415 MB, because equal values sit next to each other and compress better.
2. **Removing partitions did not make Athena slower, it made it 10× more expensive.**
   - A one-day query on the week table showed no time difference (1.91 s vs 2.14 s), but scanned 26.6 MB → 262.6 MB, and Athena bills by bytes scanned.
   - *Why:* every file had to be opened, and each file's `created_at` range covered the whole week, so nothing could be skipped. I attribute the unchanged time to Athena spreading the extra bytes over more servers. DuckDB, on one disk, became 2.6× slower cold.
3. **Reading 2 columns instead of 7 cut Athena's scan to exactly the size of those 2 columns.**
   - 116.6 MB → 13.9 MB on S: `repo_id` (13.56 MB) + `event_type` (0.38 MB) = 13.94 MB compressed. *Why:* Parquet stores each column separately.
4. **"Small files were faster" turned out to be about row groups, not files.**
   - In the first round, 24 hourly files beat 1 daily file. Keeping 1 file and only splitting it into 24 row groups already made S 1.5–2.2× faster.
   - *Why:* DuckDB hands work to threads by row group, and the daily file had just one, so one thread did all the reading. On M there are already 7 files to share, and the effect almost disappears.

**PostgreSQL (row storage, execution plans compared with `EXPLAIN ANALYZE`)**

5. **The same indexes helped or hurt depending on the plan the planner chose.**
   - On L, a 0.48 MB BRIN index made a one-day query 5× faster (cold 110 s → 21 s). On M, the same index made it 1.8× slower warm (3.4 s → 6.1 s): the planner expected little work and dropped the parallel plan, and a single process then sorted 3.9M rows on disk.
   - A B-tree made an aggregation (Q1) 6× slower on M (cold 37.5 s → 228.7 s), because the planner walked the whole index to avoid a sort and read the table in random order. On L it ignored the index, and both took 196 s.
6. **The same warm query took 3 s or 40 s, depending on which query ran just before it** (one repo, L, no index).
   - It was slow every time it followed Q1 and never otherwise. Q1 writes about 6.3 GB of temporary files, and the 14.2 GB table barely fits in memory, so I believe those files push the table out of the cache. I did not measure the cache directly.
7. **Raising `work_mem` (4 MB → 256 MB) made warm queries slower** (first round, M: Q1 16.1 s → 21.9 s; the default settings were measured once, as a reference).
   - *Why:* with more memory the planner stopped using parallel workers, and with the data already in memory the CPU was the bottleneck.

**Engines**

8. **Up to a week, DuckDB on one machine was fastest in 31 of 32 cells. At one month, Athena was faster on heavy queries.**
   - On L cold, Athena was 1.8–3.3× faster on Q1, Q3, Q6 and Q7a (full scan: 9.1 s vs 26.6 s). DuckDB still won small lookups (Q5: 0.69 s vs 1.9 s), where Athena's fixed cost of 1–2 s per query dominates.
   - *Why:* the full scan is limited by the EC2 disk (125 MB/s), and Q1 by its 4 vCPUs (cold and warm take the same time). Athena's time grew much less as the data grew.
   - The one exception up to a week was a PostgreSQL B-tree finding one repo in 0.12 s, against 0.35 s for DuckDB on unsorted files.

Other results:
- **Cost break-even:** an always-on EC2 ($151/month) running DuckDB is cheaper than Athena only above a certain number of queries per hour: for a full scan, 57 on M and 13 on L. For a tiny query it takes 4,343 ([details](docs/phase6-engine-results.en.md#break-even-an-always-on-ec2-vs-athena)).
- Parsing raw JSON instead of reading the pre-flattened table made Q4 **52× (S) to 338× (M) slower** cold.
- Reading Iceberg directly from S3 instead of a local copy cost 24–40% on large scans and up to 97% on tiny ones (first round, measured once).

![Engines on L, cold median, log scale](bench/report/output/second_round/phase6_L_cold.png)

## What I tested

I changed **one thing at a time** and kept everything else the same: the same July 2026 data, the same 7 queries, the same server.
You can also explore the results in the Benchmark tab of the [live dashboard](https://gh-archive-lakehouse.streamlit.app/).

### Experiments

**Table layout: same engine, different storage.** Gray is the baseline, blue is the change. Each pair has its own scale.

<img src="bench/report/output/second_round/readme_experiments.png" width="600" alt="Five layout experiments, baseline against change. Removing partitions raises the Athena scan from 26.6 to 262.6 MB. 24 row groups cut Q3 from 1.28 to 0.57 s. Sorting cuts a one-repo lookup from 1.56 to 0.05 s. Reading 2 columns cuts the scan from 116.6 to 13.9 MB. Raw JSON raises Q4 from 0.05 to 17.6 s.">

**Query engine: same table, different engine.** On a month of data, Athena reads everything faster. For a small query, DuckDB stays ahead at every size.

<img src="bench/report/output/second_round/readme_engines.png" width="600" alt="DuckDB and Athena on one day, one week and one month. Reading everything for a month takes DuckDB 26.6 s and Athena 9.1 s. Reading one day out of a month takes DuckDB 0.69 s and Athena 1.93 s.">

Both charts show second-round runs with caches emptied first (cold). PostgreSQL, with and without indexes, is in the [engine report](bench/report/output/second_round/phase6_engines.md) (Korean).

<details>
<summary>Full experiment list</summary>

| ID | What changes | Baseline → variant | Query | Engines |
|---|---|---|---|---|
| E1 | Partitioning | `day(created_at)` partitions → no partitions | Q5 | DuckDB, Athena |
| E2 | File size | 1 file per day → 24 hourly files per day, plus a control: 1 file with 24 row groups (shown above) | Q1–Q3 | DuckDB |
| E3 | Row order | unsorted → sorted by `repo_id` within each day | Q6 | DuckDB |
| E4 | Columns read | all 7 columns → 2 columns | Q7a vs Q7b | DuckDB, Athena |
| E5 | Storage format | typed columns (silver) → raw JSON string (bronze) | Q4 | DuckDB |
| Engines | Query engine | DuckDB (local copy), Athena (S3), PostgreSQL (heap, heap + indexes) | Q1–Q7 | all |

The first round (2026-12-06) covered S and M. The second (2026-12-26) repeated it and added L, E3 and the E2 control.
On L, PostgreSQL was measured only on Q1, Q5 and Q6, and layout experiments only on E4.

</details>

### Queries and data

- **Data:** one day (S, 07-22), one week (M, 07-20 to 07-26) and one month (L, 07-01 to 07-30) of July 2026, UTC.
- **Server:** one EC2 m7i.xlarge (4 vCPU, 16 GB, gp3 125 MB/s), created only for the session and destroyed afterwards.
- **Data limit:** GH Archive does not capture every GitHub event. Google [estimates](https://opensource.googleblog.com/2026/09/how-much-should-you-trust-your-oss-data.html) it has held about half of them, or fewer, since 2025 (their estimate, not measured here). Dashboard counts describe the collected events only. Push, create and delete events are present in only some hours of a day (5 of 24 on 2026-12-31, counted in the raw files), so the `code` and `repo_activity` trends mostly follow these gaps. The benchmark is not affected, because everything reads the same fixed data.

<details>
<summary>The 7 queries</summary>

| Query | Question |
|---|---|
| Q1 | Trending repos |
| Q2 | Contributor retention |
| Q3 | Activity trends by event category |
| Q4 | PR label usage |
| Q5 | One day |
| Q6 | One repo |
| Q7a / Q7b | All 7 columns / only 2 columns |

The SQL is frozen in [`bench/queries/v1/`](bench/queries/v1/). The Q3 file is still called `q3_language_trends` because past results use that name ([ADR-034](docs/adr/034-rename-activity-trends-mart.en.md)).

</details>

### How the measurements are kept honest

- **Same data, same SQL:** tables are copied once and never changed ([ADR-029](docs/adr/029-benchmark-scale-tables.en.md)), and a test fails if a query file changes.
- **Same answers:** every engine's results are compared by hash. There were no mismatches.
- **No shortcuts:** result caches are off, query order is shuffled, and each number is the median of 5 runs.
- **No hand-copied charts:** every report table and chart is generated from the raw result files.
- **Repeated rounds:** results that differ too much between two identical rounds (5% for local engines, 15% for Athena) are marked *unstable*.

**The first round failed that last check: 48 of 100 cells were unstable.** So for the second round I wrote down the rules and predictions before measuring ([ADR-033](docs/adr/033-second-round-preregistration.en.md)), and 18 of 184 cells were unstable.
I still don't know why the first session started slow, so I can't say the new rules fixed it. From unstable cells I only say which side is faster, and only when both rounds agree by at least 1.3× ([ADR-032](docs/adr/032-direction-only-conclusions.en.md)). [Details](docs/phase5-6-second-round-results.en.md#consistency-and-reproducibility)

### Full results

**Second round (newest):** [analysis](docs/phase5-6-second-round-results.en.md) · [layout report](bench/report/output/second_round/phase5_layout.md) · [engine report](bench/report/output/second_round/phase6_engines.md). Generated reports are in Korean.

<details>
<summary>First round and earlier checks</summary>

- Layout experiments: [analysis](docs/phase5-layout-results.en.md) · [generated report](bench/report/output/phase5_layout.md)
- Engine comparison: [analysis](docs/phase6-engine-results.en.md) · [generated report](bench/report/output/phase6_engines.md)
- Harness reproducibility check (phase 4): [docs/phase4-repro-results.en.md](docs/phase4-repro-results.en.md)

</details>

## What I designed

### Architecture

<img src="docs/architecture/architecture.png" width="600" alt="Architecture: EventBridge and Lambda load GH Archive into S3 raw every hour. A daily MWAA Serverless job builds bronze, silver and gold Iceberg tables with dbt and Athena, then writes JSON exports and Claude insights for the Streamlit dashboard. Frozen copies of silver feed the benchmark on DuckDB, Athena and PostgreSQL.">

- **Daily run, no laptop needed:** at 03:30 UTC, MWAA Serverless runs `dbt build`, then table maintenance, gold exports and AI insights in parallel.
- **Monitoring:** Grafana Cloud shows [pipeline status](https://orangehallway460.grafana.net/public-dashboards/90d7bd45134f47558155680965465582) from CloudWatch and [GitHub activity](https://orangehallway460.grafana.net/public-dashboards/06962970609341a39a62776dbca93313) from the gold tables, through a read-only AWS role with no stored keys ([ADR-036](docs/adr/036-grafana-dashboards.en.md)). Alerts stay in CloudWatch and SNS.
- **When something breaks:** runbooks for a [daily job failure](docs/runbooks/daily-job-failure.en.md), for [missing hourly files](docs/runbooks/ingest-failure.en.md) and for [restoring data from Iceberg snapshots](docs/runbooks/iceberg-restore.en.md).
- **Built with:** AWS Glue as the catalog, Athena as the write engine, and Terraform for all AWS resources. Details: [docs/pipeline.md](docs/pipeline.md).

The pipeline's output on the [live dashboard](https://gh-archive-lakehouse.streamlit.app/) (screenshots show data through 2026-12-24):

[![Daily event count for each of the 9 event categories](docs/screenshots/dashboard_activity.png)](https://gh-archive-lakehouse.streamlit.app/)

<details>
<summary>More screenshots: trending repos, PR labels</summary>

![Top 20 trending repos by 7-day rolling contributors](docs/screenshots/dashboard_trending.png)

![Top 20 PR labels by number of labeled PRs](docs/screenshots/dashboard_labels.png)

</details>

Pipeline status on the [public Grafana dashboard](https://orangehallway460.grafana.net/public-dashboards/90d7bd45134f47558155680965465582) (screenshot from 2026-12-27):

[![Grafana pipeline dashboard: daily job runs, ingestion, storage and Athena scan metrics](docs/screenshots/grafana_pipeline.png)](https://orangehallway460.grafana.net/public-dashboards/90d7bd45134f47558155680965465582)

<details>
<summary>GitHub activity on Grafana</summary>

[![Grafana activity dashboard: events per day by category, trending repositories and most used PR labels](docs/screenshots/grafana_activity.png)](https://orangehallway460.grafana.net/public-dashboards/06962970609341a39a62776dbca93313)

</details>

### Key design decisions

Each decision has an ADR with the alternatives I rejected ([docs/adr/](docs/adr/README.md)).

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

- **My part:** I made the design decisions (each one is an ADR with the alternatives I rejected) and reviewed every pull request.
- **The code** was written with a coding agent (Claude Code) under the rules in [CLAUDE.md](CLAUDE.en.md) (English translation): simple, readable code, one purpose per pull request, and every line explainable by me as the reviewer.
- **Commands that cost money** (`terraform apply`, Athena benchmark runs, deployments) are run by me by default. For the second round I approved the agent running them: creating the tables, running the measurement session and deleting the server.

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

### EC2 measurement sessions

| Session | Time | Cost | Procedure or result |
|---|---|---|---|
| First round (setup, two rounds, evidence) | about 5 hours | about $2 | [README as of the first round](https://github.com/jiminRolandSong/gh-archive-lakehouse/blob/ffd386d/bench/ec2/README.en.md) |
| Second round (three rounds) | about 11 hours | – | [bench/ec2/README.en.md](bench/ec2/README.en.md) |
| Reproduction on a clean EC2 (setup, one round) | about 1.5 hours | about $0.3 | [same answers and conclusions](docs/phase7-reproduction.en.md) |

### Running cost

**The pipeline costs about $10 a month** (Cost Explorer, 2026-12-07–10 average $0.32 a day).

| Item | Per day |
|---|---|
| NAT public IPv4 address | $0.12 |
| NAT instance (t4g.nano) | $0.10 |
| S3 | $0.06 |
| NAT 8 GB disk | $0.02 |
| Athena | $0.01 |
| MWAA Serverless | $0.006 |

Lambda and CloudWatch did not show up on the bill. Benchmark sessions are one-off costs on top of this.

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
