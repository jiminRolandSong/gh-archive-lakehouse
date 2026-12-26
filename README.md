# GH Archive Lakehouse Benchmark

[한국어](README.ko.md) · English

I store GitHub event data ([GH Archive](https://www.gharchive.org/)) as Apache Iceberg tables on S3,
run **the same queries on the same data** while changing only the table layout or only the query engine,
and explain **why** the results differ by looking at how the data is stored.

The project has two parts:

| | What it is | Where to read more |
|---|---|---|
| **Tested** | 4 table-layout experiments and an engine comparison (DuckDB, Athena, PostgreSQL), with a reason for each result | [What I tested](#what-i-tested) |
| **Designed** | A daily lakehouse pipeline on AWS that produces the data being measured, plus a benchmark harness built so the numbers can be trusted | [What I designed](#what-i-designed) |

## Key findings

All numbers come from report files generated from raw results ([layout report](bench/report/output/phase5_layout.md), [engine report](bench/report/output/phase6_engines.md), both in Korean).
"S" = one day (3.9M rows, 117 MB), "M" = one week (27.9M rows, 795 MB).
Both fit in the 16 GB of memory on the test machine, so these results describe data of this size, not data larger than memory.

**Table layout (Iceberg on S3)**

1. **Removing partitions did not make Athena slower, it made it 10× more expensive.**
   A one-day query on the week table took about the same time (2.16 s → 2.38 s), but scanned 26.6 MB → 262.6 MB.
   Athena bills by bytes scanned, so the cost grew about 10×. *Why:* without a partition value in the metadata, every file had to be opened,
   and each file's `created_at` range covered the whole week, so min/max statistics could not skip anything. Athena spread the extra bytes over more servers, which hid them in the wall-clock time.
2. **Reading 2 columns instead of 7 cut Athena's scan to exactly the size of those 2 columns.**
   116.6 MB → 13.9 MB on S. `repo_id` (13.56 MB) + `event_type` (0.38 MB) = 13.94 MB compressed.
   *Why:* Parquet stores each column separately, so an engine reads only the column chunks a query uses.
   Time dropped less than bytes (to 1/3–1/5) because every Athena query pays about 1 s of fixed overhead.
3. **Putting a whole day into one row group cost more than splitting it into 24 small files** (S, DuckDB: Q2 0.44 s with 1 daily file → 0.26 s with 24 hourly files).
   This does not overturn "small files are slow". The daily file lost for a different reason: Athena wrote all 3.9M rows of the day as a single row group.
   *Why:* in that one row group some columns fell back from dictionary to plain encoding (about 2× larger),
   and DuckDB had only one unit of parallel work. On M the daily table already has 7 files, and the gap mostly disappears.

**PostgreSQL (row storage, M, execution plans compared with `EXPLAIN ANALYZE`)**

4. **Adding a B-tree index made a query 6× slower** (Q1 cold: heap 35.9 s → with indexes 211.5 s).
   *Why:* Q1 needs its input sorted by `repo_id`, so the planner walked the whole `repo_id` B-tree and fetched all 27.85M rows from the heap in index order.
   The heap is stored in time order, so on a cold run this became random disk reads. Reading the table once and sorting it was much faster.
   An index helps when a query selects few rows; Q1–Q3 read the whole week.
5. **Raising `work_mem` (4 MB → 256 MB) made warm queries slower** (heap Q1 warm 16.1 s → 21.9 s, Q2 8.3 s → 11.3 s; the default settings were measured once, as a reference).
   *Why:* with more memory the planner stopped using parallel workers (with that much memory, the cost model saw little gain in splitting the work).
   When the data is already in memory the CPU is the bottleneck, so the serial plan lost to the default plan that used 3 cores.
   PostgreSQL also stores the M data as a 3.28 GB heap, about 4× the 795 MB of Parquet, which is most of why it was 10–60× slower than DuckDB here.

**Engines**

6. **At this size, DuckDB was fastest in all 32 engine cells, but Athena gets close on large scans.**
   On small queries Athena's fixed overhead of about 1–1.5 s per query dominates (Q4: 0.010 s vs 1.28 s). On the full 795 MB scan the gap is 1.7× (5.56 s vs 9.56 s),
   because Athena reads with many servers while DuckDB is limited by one EC2 disk (125 MB/s) and 4 vCPUs. With data larger than one machine's memory and disk, the order could change; that was not measured.

Other results:
- **Cost break-even:** an always-on EC2 ($151/month) running DuckDB is cheaper than Athena only above 57 (full scan) to 4,343 (tiny query) runs per hour on M, depending on the query. Below that, Athena is cheaper ([details](docs/phase6-engine-results.en.md#break-even-an-always-on-ec2-vs-athena)).
- Parsing raw JSON (`payload` string) instead of reading the pre-flattened table made Q4 **45× (S) to 280× (M) slower**.
- Reading Iceberg directly from S3 instead of a local copy cost 24–40% on large scans and up to 97% on tiny ones (request round trips),
  but one large cold scan was faster from S3 than from the EC2 disk.

![Engines on M, warm median, log scale](bench/report/output/phase6_M.png)

## What I tested

### Experiments

Each experiment changes **one thing**. Layout experiments fix the engine; the engine comparison fixes the table.

| ID | What changes | Baseline → variant | Query | Engines | Principle |
|---|---|---|---|---|---|
| E1 | Partitioning | `day(created_at)` partitions → no partitions | Q5 (one day) | DuckDB, Athena | Partition pruning |
| E2 | File size | 1 file per day → 24 hourly files per day | Q1–Q3 | DuckDB | Small files, row groups |
| E4 | Columns read | all 7 columns → 2 columns | Q7a vs Q7b | DuckDB, Athena | Columnar storage |
| E5 | Storage format | typed columns (silver) → raw JSON string (bronze) | Q4 | DuckDB | Cost of semi-structured data |
| Engines | Query engine | DuckDB (local copy), Athena (S3), PostgreSQL (heap, heap + indexes) | Q1–Q7 | all | Where each engine's time goes |

The numbers on this page are from the first round. A second round (2026-12-26) added E3 (sort order), a row group control for E2 and the L scale (one month), and changed some of the conclusions here: [second-round results](docs/phase5-6-second-round-results.en.md).

### Queries and data

- 7 frozen queries ([`bench/queries/v1/`](bench/queries/v1/)): trending repos (Q1), contributor retention (Q2), activity trends by event category (Q3),
  PR label usage (Q4), one day (Q5), one repo (Q6), all columns vs two columns (Q7a/Q7b).
- The Q3 query ID stays `q3_language_trends` because the SQL files and past results are frozen under that name ([ADR-034](docs/adr/034-rename-activity-trends-mart.en.md)).
- Fixed period: July 2026, UTC. S = 07-22, M = 07-20 to 07-26.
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

**Conclusions come only from stable cells, because reproducibility did not fully pass.**
48 of 100 cells differed between the two official rounds by more than the threshold. These cells are marked *unstable* in the reports, and no size ("how many times faster") is concluded from them.
From an unstable cell I only draw a direction ("A is faster than B") when all three rounds agree by more than 1.3× ([ADR-032](docs/adr/032-direction-only-conclusions.en.md)). I wrote that rule after seeing the results, which is why it is used for direction only.
What I found about the failures: the first round was consistently 6–11% slower for DuckDB and PostgreSQL; CPU steal was 0, and a third diagnostic round matched the second.
I could not find the cause from inside the VM.
Details: [layout results](docs/phase5-layout-results.en.md#reproducibility).

### Full results

- Layout experiments: [analysis](docs/phase5-layout-results.en.md) · [generated report](bench/report/output/phase5_layout.md) (Korean)
- Engine comparison: [analysis](docs/phase6-engine-results.en.md) · [generated report](bench/report/output/phase6_engines.md) (Korean)
- Harness reproducibility check (phase 4): [docs/phase4-repro-results.en.md](docs/phase4-repro-results.en.md)

The analysis documents are also available in Korean. The generated reports are tables and charts with Korean labels.

## What I designed

### Architecture

```mermaid
flowchart LR
    GHA[GH Archive<br/>hourly JSON] -->|EventBridge, hourly| L[Lambda]
    L --> RAW[(S3 raw)]
    RAW --> B[bronze_events<br/>Iceberg, JSON payload]
    B -->|dbt-athena| S[silver_events<br/>silver_pr_labels]
    S -->|dbt-athena| G[gold marts]
    G --> EX[(S3 exports)]
    G --> AI[Claude insights]
    AI --> EX
    EX --> ST[Streamlit]
    S -.->|CTAS copy, frozen| BT[(benchmark tables<br/>per scale)]
    BT --> DK[DuckDB]
    BT --> AT[Athena]
    BT --> PG[PostgreSQL]
```

The pipeline runs every day without a laptop: MWAA Serverless at 03:30 UTC runs `dbt build`, then table maintenance, gold exports and AI insights in parallel.
When something breaks, the runbooks say what to do: [daily job failure](docs/runbooks/daily-job-failure.en.md), [restoring data from Iceberg snapshots](docs/runbooks/iceberg-restore.en.md).
Catalog: AWS Glue. Write engine: Athena. All AWS resources are in Terraform. Details: [docs/pipeline.md](docs/pipeline.md).

### Key design decisions

Each decision has an ADR with the alternatives I rejected ([docs/adr/](docs/adr/README.md), 33 records).

| Decision | Why | ADR |
|---|---|---|
| Athena as the write engine, Glue as the catalog | Most mature dbt + Iceberg support at the time, compaction and snapshot cleanup in SQL, Glue readable by every engine. Fewer new tools to learn at once | [001](docs/adr/001-write-engine-athena.en.md) |
| bronze (raw JSON) + silver (typed columns only) | Keep raw data replayable, keep silver small and benchmark-focused; makes E5 possible | [004](docs/adr/004-schema-bronze-silver.en.md), [006](docs/adr/006-silver-schema-and-partition.en.md) |
| Partition by `day(created_at)`, no sort, 7-day snapshots | Matches daily incremental loads; sort order is left for E3 | [006](docs/adr/006-silver-schema-and-partition.en.md), [007](docs/adr/007-sort-compaction-snapshots.en.md) |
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
and every line explainable by me as the reviewer. Commands that cost money (`terraform apply`, Athena benchmark runs, deployments) were run by me, not the agent.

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
make report ARGS="--until 20261206T061858Z --rounds bench/results/ec2_session_20261206/r1.txt bench/results/ec2_session_20261206/r2.txt bench/results/ec2_session_20261206/r3.txt"
```

The official EC2 session (setup, two rounds, evidence collection) is in [bench/ec2/README.en.md as of the first round](https://github.com/jiminRolandSong/gh-archive-lakehouse/blob/ffd386d/bench/ec2/README.en.md). It took about 5 hours and cost about $2. A reproduction on a clean EC2 (setup + one round) gave the same answers and conclusions: [docs/phase7-reproduction.en.md](docs/phase7-reproduction.en.md).

**Running the pipeline costs about $10 a month** (Cost Explorer, 2026-12-07–10 average $0.32 a day). The NAT instance (t4g.nano) and its public IPv4 address are about 70% ($0.10 + $0.12 a day), followed by S3 $0.06, the NAT's 8 GB disk $0.02, Athena $0.01 and MWAA Serverless $0.006. Lambda and CloudWatch did not show up on the bill. Benchmark measurements are one-off costs on top of that: about $2 for the official session and about $0.3 for the reproduction.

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
