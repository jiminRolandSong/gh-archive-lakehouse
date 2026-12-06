# Phase 6: Engine comparison results (2026-12-06)

[한국어](phase6-engine-results.md) · English

## Summary

- **DuckDB (EC2 local copy) was fastest in all 32 cells** (28 direction confirmed). On small queries Athena's fixed cost of 1–1.5 s per query makes the gap large (Q4 128×); on the full 795 MB scan it narrows to 1.7×.
- **PostgreSQL was 10–60× slower than DuckDB on Q1–Q3.** As row storage, the same data is a 3.28 GB heap, about 4× the 795 MB of Parquet.
- **In PostgreSQL an index made Q1 6× slower, and raising `work_mem` removed the parallel plan and made warm runs slower** (based on execution plans).
- Reading directly from S3, the network took 24–40% of large scans and up to 97% of small queries.
- Condition: results are for up to one week (795 MB), a size that fits in the test server's memory.

Results of keeping the table (`silver_day`) fixed and changing only the engine.
Each engine runs in a different place and is billed differently, so this is not a controlled experiment but a **context comparison with the conditions written down** (design §0).
The official tables and charts are generated from result files by `bench/report/output/phase6_engines.md` (the report itself is in Korean).
This is a translation of the Korean original; if the two differ, the Korean version is the source.

## What was run
Measured in the same EC2 session as phase 5 (2026-12-06). Rounds, run_ids, check files and the handling of diagnostic round 3 are the same as in "What was run" in [the phase 5 results](phase5-layout-results.en.md).
Tables use round 2 values (`make report ARGS="--until 20261206T061858Z"`).
PG default settings (Q1–Q3 × heap and index) and DuckDB direct S3 reads were measured **once each**. They have no reproducibility check, so they are reference values; PG is explained through its execution plans (EXPLAIN).

## Conditions
| Engine | Runs on | Data location | Cost basis |
|---|---|---|---|
| DuckDB 1.5.5 | Benchmark EC2 m7i.xlarge (4 vCPU, 16 GB, gp3 50 GB baseline performance) | Iceberg copy on the EC2 local disk (downloaded from same-region S3, transfer cost 0) | EC2 hourly price × run time |
| Athena (engine 3) | AWS serverless (client on the same EC2) | S3 (us-east-1) | TB scanned × $5, 10 MB minimum per query |
| PostgreSQL 16 heap, index | Same EC2 | PG tables (copy loaded with COPY) | EC2 hourly price × run time |
| (previous architecture) Snowflake | X-Small warehouse | Snowflake native tables | Credits × run time (60 s minimum billing) |

By the first-round scope, PG is measured only at M × Q1–Q3 (ADR-015). The main PG results use the ADR-028 settings.

## Consistency
All 16 (scale, query) pairs had **0 invalid cells** (`consistency_20261206T061126Z.jsonl`). DuckDB, Athena, PG (heap and index, including default settings), DuckDB direct S3 reads,
and for M Q1–Q4 the Snowflake baseline too, returned the same row counts and hashes. No engine gave a different answer.

## Reproducibility re-check (ADR-030 decision 1)
Phase 4 passed 38/44 → this time rounds 1 and 2 failed 48 of 100 cells (`repro_20261206T050418Z.jsonl`). Failed cells are marked **unstable** in the tables.
The investigation (only round 1 was 6–11% slower, steal 0, diagnostic round 3) is in "Reproducibility" in [the phase 5 results](phase5-layout-results.en.md#reproducibility).
"Fastest" in the engine comparison is decided by the ADR-032 direction-confirmed rule: the same run was fastest in all three rounds and at least 1.3× faster than the second.

## Engine comparison
**DuckDB (EC2 local copy) was fastest in all 32 cells, and 28 of them are direction confirmed** (ADR-032).
The 4 unconfirmed cells are M Q1 and Q3 (cold and warm). In at least one round the gap to Athena was below 1.3×, meaning the two are close on large aggregations.

Picking only cells without the unstable mark:

| Scale | Query | DuckDB | Athena | Athena/DuckDB |
|---|---|---|---|---|
| S cold | Q2 | 0.44 s | 3.24 s | 7.3× |
| S cold | Q6 | 0.27 s | 1.93 s | 7.2× |
| S cold | Q7b | 0.12 s | 1.50 s | 12× |
| M cold | Q6 | 1.14 s | 2.18 s | 1.9× |
| M cold | Q7a | 5.56 s | 9.56 s | 1.7× |
| M warm | Q4 | 0.010 s | 1.28 s | 128× |

PG (M, Q1–Q3) was 10–60× slower than DuckDB. For example, Q2 cold heap 28.4 s and index 28.3 s vs DuckDB 1.24 s (unstable); Q3 cold index 48.0 s.

Interpretation:
- **Athena has a fixed cost of 1–1.5 s per query.** Even Q4, which reads almost nothing (0.3 MB scanned), takes 1.3 s. That is planning, server assignment and writing the result.
  So the smaller the query, the larger the ratio to DuckDB (Q4 128×).
- **On large scans the gap shrinks.** M Q7a (795 MB scanned) is 1.7×, and M Q3 cold is 3.08 vs 3.68 s (DuckDB cell unstable). Athena reads with several servers,
  while DuckDB is capped by one EC2 disk (gp3 125 MB/s) and 4 vCPUs. At the L scale the order could flip (second round, not measured).
- **PG is slow because of its storage structure.** A PG heap is row storage, so even when Q1–Q3 use two or three columns, whole rows are read. The same M data is 3.28 GB in PG (heap)
  but 795 MB as Iceberg Parquet (columnar, compressed). On top of that, aggregation sorts spill to disk (external merge in EXPLAIN).
- **Cost:** per-query cost is lowest for DuckDB in every cell. But that divides the EC2 price only over run time; counting all the time the EC2 is on changes it (see limitations).
  Athena bills by bytes scanned: one M Q7a run costs $0.0036, and the same query reading only two columns costs $0.00044 (phase 5 E4).

## DuckDB local copy vs direct S3 read (ADR-011)
On the same EC2, the same table was read directly from S3 and measured once (`duckdb_s3_silver_day_*`). Network share = (S3 − local) / S3.

- S3 was usually 1.3–2.5× slower. The network share was 24–40% on large scans (Q1–Q3) and larger for smaller queries (Q4 warm 97%, Q6 warm 78–83%).
  Small queries do almost no computation, so S3 request round trips (metadata, manifests, opening files) are most of the time.
- **Exception: M Q7a cold was faster from S3** (5.56 → 4.91 s). On a query that reads all 795 MB, the local cold run reads from disk (gp3, throughput set to 125 MiB/s),
  and we believe S3 served many requests in parallel and delivered faster. The same query warm (read from the page cache) is 2.6× faster locally.
  However, the local cold run works out to about 143 MB/s, slightly above the gp3 setting (about 131 MB/s). Overlap of decompression and reading may explain it, but this was not checked
  (the same kind of open question as the PG cold read speed in `bench/CACHES.md` "not yet resolved"). So we only say it is **near** the disk throughput limit.
  It is not "the local copy is always faster" but a question of **which is the limit: disk throughput or S3 parallel throughput**.
- Laptop (Korea → us-east-1) XS reference: about 4 s per query from S3, much slower. That is the share of out-of-region network, so it is not mixed with EC2 values.

These were measured once, so per-cell sizes are reference values; only the directions (smaller queries have a larger network share, large cold scans are capped by disk) are conclusions.

## PostgreSQL: cases where settings and indexes changed the execution plan (ADR-030 decision 3)
Evidence: `explain_pg_q{1,2,3}_silver_day_m_{heap,index}_{default,tuned}_20261206T05*.txt` (EXPLAIN ANALYZE, BUFFERS, SETTINGS).
Times for the default settings were measured once and are reference values; conclusions come from differences in the execution plans.

**1. Creating an index made Q1 6× slower** (cold heap 35.9 s → index 211.5 s; the index cell has no unstable mark).
- Q1 is a 7-day moving sum per `repo_id` (window function), so it needs input sorted by `repo_id`.
- In the index schema, to avoid a large sort, the planner chose an Index Scan that walks the `repo_id` B-tree **from start to end** (under an Incremental Sort).
  That walk fetches 27.85M rows from the heap one by one in B-tree order (BUFFERS: shared hit 27,341,711 + read 430,571).
- The heap is stored in time order, unrelated to `repo_id` order, so on a cold run this becomes random disk reads. It is much slower than the heap plan that reads sequentially once and sorts (Seq Scan + disk sort).
- ADR-028's `random_page_cost = 1.1` (SSD assumption) makes random reads look cheap and encourages this plan. But the planner chose the same plan with the default (4.0), and it was slower when warm (61.2 s).
- A B-tree is meant for selecting few rows (queries like Q6), but the first-round PG queries (Q1–Q3) all read the whole week. **For these queries the index hurt.**

**2. With the "tuned" settings, warm runs were actually slower** (heap Q1 warm 21.9 → default 16.1 s, Q2 warm 11.3 → 8.3 s).
- With the defaults (`work_mem` 4 MB), the planner chose a **parallel plan**: Gather Merge + 2 workers, each doing a disk sort (external merge).
- With ADR-028 (`work_mem` 256 MB, up to 4 workers), it chose a **serial plan**: one Seq Scan + in-memory sort and HashAggregate. With plenty of memory, the benefit of splitting into parallel work became small in the cost model.
- Warm (data in memory), CPU is the bottleneck, so the default plan using 3 cores (leader + 2 workers) wins. Cold, both are bound by disk, so the difference is small (Q1 cold 1.05×).
- In other words, raising `work_mem` brings both the benefit "sorts don't spill to disk" and the cost "less parallelism". One server-sized configuration (ADR-028) is not the best for every query.

## PostgreSQL load and indexes
For M (27.85M rows) (`postgres_load_silver_day_m_*_20261206T*.jsonl`):

| Item | Time | Size |
|---|---|---|
| Load (CSV conversion + COPY + VACUUM) | 96–101 s | heap 3.28 GB (about 4.1× the 795 MB Parquet) |
| `created_at` BRIN | 2.9 s | 0.12 MB |
| `repo_id` B-tree | 12.6 s | 245.8 MB |

The same data in row storage without compression is about 4× larger than compressed columnar Parquet. This size difference explains most of PG's Q1–Q3 times.

## BRIN and Iceberg min/max statistics: same principle, different unit
Neither is an "index that finds values one by one". Both are summaries (zone maps) that **store only the min and max of a range and skip whole ranges that can't match the filter**.

| | PostgreSQL BRIN | Iceberg + Parquet |
|---|---|---|
| Summary unit | Block range (default 128 pages = 1 MB) | Data file (per-column lower/upper bounds and partition values in the manifest) + row groups inside the file (Parquet statistics) |
| Where it lives | An index inside the database | Table metadata files (any engine can read them) |
| Size (this project, M) | `created_at` BRIN about 0.1 MB (table 3.28 GB) | Statistics for 7 files, a few KB of manifest |
| When it helps | When physical order follows the column (high correlation) | When each file and row group has a narrow value range with little overlap |
| In this project | Not used, because Q1–Q3 all read the whole week. The correlation (`pg_stats.correlation`) was not recorded because of a quoting error in the recording script (`after.log` item 5) | Effective only at the partition (day) level. Inside files there is one row group and rows are not in time order, so nothing can be skipped (phase 5 facts 1 and 2) |

A B-tree (`repo_id`, 245.8 MB), by contrast, points to the location of every value, so it is large and strong when selecting few rows (queries like Q6).
As seen in phase 4, when the planner picks a full B-tree walk for a large aggregation, it becomes much slower.

## Which engine for which situation
What can be said from this measurement (S and M, up to one week, 27.85M rows):

- **Frequent small lookups:** DuckDB (local copy) wins by far (7–128× faster than Athena in cells without the unstable mark). Athena's fixed cost of over 1 s per query hurts small queries.
  But DuckDB carries the operational burden of keeping a copy and keeping the EC2 running.
- **Occasional large aggregations:** the gap shrinks to under 2× (M Q7a 1.7×, M Q6 cold 1.9×). Athena, which needs no running server, is reasonable here.
  In Athena, partitions and reading only the needed columns change **cost** more than time (phase 5 E1 about 10×, E4 about 1/8).
- **Reading directly from S3 without moving data:** in the same region, DuckDB direct S3 reads can be close to local (1.3–1.5×) or even faster on large scans.
  Small queries lose a lot to request round trips.
- **PostgreSQL:** for analytical queries like these (read widely and aggregate), row storage makes it more than 10× slower. Indexes and settings can help or hurt depending on the shape of the query, so decide by looking at the execution plan.

The L scale (one month) and E3 (sorting) are in the second round and were not measured. At larger scales, the order of Athena and DuckDB could change.

## Limitations
- DuckDB and PG results come from one EC2 instance (4 vCPU). The number of Athena servers is unknown.
- Cost is converted in proportion to EC2 run time, so the whole time the EC2 was on (setup, idle) is not included. Athena, billed per query, has no idle cost.
- The Snowflake baseline is the previous architecture, measured on 2026-11-28 from a laptop client, and can't be re-measured (ADR-027).
- PG default settings and DuckDB direct S3 reads are reference values measured once.
- With 48/100 failing the reproducibility check, many cells are unstable. Conclusions were drawn only from unmarked cells, direction-confirmed cells (ADR-032, direction only), and execution plans.

## Related rules and decisions

- Repository rules: [CLAUDE.md](../CLAUDE.md) §5-8 (tables and charts are generated from result files), §5-9 (the engine comparison fixes the table). CLAUDE.md is in Korean.
- Decisions: [ADR-008](adr/008-engine-scope.en.md), [ADR-011](adr/011-data-location.en.md), [ADR-028](adr/028-phase4-pg-settings-and-reproducibility.en.md), [ADR-030](adr/030-reproducibility-and-pg-settings-revisited.en.md), [ADR-032](adr/032-direction-only-conclusions.en.md)
