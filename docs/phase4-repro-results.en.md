# Phase 4: EC2 reproducibility check results (2026-12-05)

[한국어](phase4-repro-results.md) · English

## Summary

- Measuring the same settings twice on EC2, **38 of 44 cells passed the reproducibility check** (5% for local engines, 15% for Athena). All 6 failures were cells with only 3 cold runs or short queries of 3 s or less.
- All engines returned the same results for every query. Q1–Q3 also matched the earlier Snowflake baseline.
- In PostgreSQL, the server-sized settings (`work_mem` 256 MB) did not make Q1 faster: the planner chose a serial sort instead of a parallel one. With indexes, it chose a full B-tree walk and the cold run was about 6× slower.
- As a result, cold runs were raised to 5, and phase 6 also measured PostgreSQL's default settings.

A record and interpretation of measuring the M scale twice with the same settings on the benchmark EC2 (m7i.xlarge, gp3 50 GB baseline performance, us-east-1).
The source data is the 2026-12-05 files in `bench/results/`. The numbers in this document come from the check and result files below;
the official phase 6 tables and charts are regenerated from result files by `bench/report/`.
This is a translation of the Korean original; if the two differ, the Korean version is the source.

## What was run

| Round | Result files (`bench/results/`) |
|---|---|
| Setup | `postgres_load_silver_day_m_{heap,index}_*.jsonl` (load and index time and size) |
| r1 | `duckdb_silver_day_m_20261205T035249Z`, `athena_silver_day_m_20261205T035519Z`, `postgres_silver_day_m_heap_tuned_20261205T035956Z`, `postgres_silver_day_m_index_tuned_20261205T043559Z` |
| r2 | `duckdb_silver_day_m_20261205T050209Z`, `athena_silver_day_m_20261205T050439Z`, `postgres_silver_day_m_heap_tuned_20261205T050916Z`, `postgres_silver_day_m_index_tuned_20261205T052134Z` |
| PG defaults | `postgres_silver_day_m_heap_default_20261205T055852Z` + 3 `explain_pg_q1_*.txt` files |
| Checks | `consistency_20261205T050129Z`, `consistency_20261205T054340Z`, `repro_20261205T055711Z` |

What happened during the run (needed to read the results)
- In r1, the first PG index run (`postgres_silver_day_m_index_tuned_20261205T041212Z`) stopped partway because the SSM session timed out.
  Only the index run was repeated on the same EC2 with the same settings and code, and that run went into r1 (`..._043559Z`). The stopped file was not deleted, only left out of the round list.
  Later measurements were detached from the session and run in the background ([`bench/ec2/README.en.md`](../bench/ec2/README.en.md)).
- The setup script stopped once because the `USER` variable is not set in an SSM shell. The variable was filled in the shell and the script re-run; the script was fixed in the same PR.

## Consistency: all equal
In both rounds, the result hashes matched across engines for all 8 M queries (0 invalid).
For Q1–Q3, five runs gave the same answer: DuckDB, Athena, PG heap, PG index and the Snowflake baseline (2026-11-28).

## Reproducibility: 38 of 44 cells passed
Criteria from ADR-028 decision 2 (local 5% / Athena 15%; short queries pass if the difference is at most 0.05 s / 0.5 s).

| Run | Passed | Failed cells (median r1 / r2) |
|---|---|---|
| PostgreSQL heap | 6 / 6 | — (all within 1.3%) |
| PostgreSQL index | 6 / 6 | — (all within 0.9%) |
| DuckDB | 14 / 16 | Q7a cold 5.975 / 5.436 s, Q7b cold 0.643 / 0.254 s |
| Athena | 12 / 16 | Q3 cold 3.706 / 4.366 s, Q4 cold 1.263 / 2.419 s, Q5 cold 2.135 / 2.824 s, Q5 warm 2.595 / 1.972 s |

Failed cells were not covered up by re-running. They remain in the check file as they are.

### Why cells failed
- **Athena: the execution time itself varies, not the queue time.** The queue time (`queue_seconds`) of the failed queries was steady at 0.05–0.17 s.
  The variation was in the execution time Athena reports (`engine_seconds`) (e.g. the three Q4 cold runs in r2 = 0.93 / 2.75 / 1.80 s).
  On shared servers, a 1–3 s query sometimes runs 1–2 s late, and with only 3 cold runs the median moves easily.
  So "judging by execution time" does not solve it (applying the same criteria to execution time still fails 3 cells: Q3, Q4, Q5 cold).
  Athena has no cache to clear, so cold and warm are the same procedure; pooling the 8 runs of both modes, only Q3 (20.5%, 0.87 s) exceeds the threshold. This is post-hoc analysis, so it is not used to change the verdict, only as input for future rules.
- **DuckDB cold Q7b: alternates between two values.** The 6 cold runs were 0.643 / 0.262 / 0.676 / 0.512 / 0.254 / 0.253 s, two clusters around 0.25 s and 0.5–0.68 s.
  Dropping the OS cache succeeded every time (`os_cache_dropped = true`). Warm (5 runs) was very stable at 0.181–0.183 s.
  The latency of the first disk read (gp3) after clearing the cache seems to vary; the exact cause was not confirmed.
  Q7a cold also differed by about 9% between rounds: r1 5.6–6.0 s, r2 5.4 s.
- In common: every failure came from **3 cold runs or short queries of 3 s or less**. PG queries of tens of seconds and DuckDB warm queries of a few seconds were within 1–2%.
- Impact: compared with the differences between engines and layouts that phase 6 compares (several to tens of times), the variation in failed cells (1.2 s or less) is small.
  But conclusions comparing 20–30% differences between short queries can't be drawn with this measurement method.

## PostgreSQL: the ADR-028 settings did not make Q1 faster
| PG heap × M × Q1 | Cold median | Warm median |
|---|---|---|
| Defaults | 38.251 s | 16.760 s |
| ADR-028 settings | 36.329 s (r1) | 22.251 s (r1) |
| PG index schema, ADR-028 settings | 213.789 s (r1) | 31.534 s (r1) |

Causes seen with EXPLAIN (ANALYZE, BUFFERS):
- **The defaults sorted in parallel; the ADR-028 settings sorted serially.** The default plan was a parallel sequential scan (2 workers) → a sort per worker (each spilling to disk) → Gather Merge.
  With the ADR-028 settings (`work_mem` 256 MB), the planner chose a single sort without parallelism (spilling about 1.1 GB to disk).
  Raising `work_mem` made the planner consider the serial sort cheaper, but in practice it could not use the 4 cores and was slower.
  Both plans spilled to temporary files, so ADR-028's premise that "the defaults are slow because they run out of memory and spill to temporary files" did not hold for this query.
- **In the index schema, the planner chose a full B-tree walk.** With `random_page_cost = 1.1`, the planner chose to read the repo_id B-tree in order
  to reduce sorting (Index Scan + Incremental Sort). Reading 27.85M rows in index order jumps around heap pages,
  so with an empty cache it was about 6× slower than a heap sequential scan (EXPLAIN execution time 219.9 s).
- Phase 1's "default Q1 cold 240 s" was measured on a temporary pre-freeze Q1 (a differently structured query), so it can't be compared directly with these numbers.

## Decision (ADR-030, 2026-12-05)
Keep the results as they are, raise cold repetitions to 5, and re-check in the first phase 6 measurement. For PG, keep the ADR-028 settings as the main results and also measure the defaults for Q1–Q3 × heap and index in phase 6. Investigate the two DuckDB cold clusters if they affect phase 6 conclusions. Differences smaller than the measurement error are not used as conclusions.

### Questions open at the time
1. **How to treat the phase 4 reproducibility criterion:** count this result (38/44) with the failure analysis as phase 4 complete,
   or fix the measurement rules (e.g. number of cold repetitions, how Athena is judged) and re-check reproducibility.
2. **Phase 6 PG settings:** keep the ADR-028 settings (fixed in advance, with this finding treated as root-cause analysis),
   switch to the defaults, or measure both. ADR-028 decided "don't re-pick settings after seeing results", so any change needs its reason recorded in an ADR.
3. Whether to **investigate why DuckDB cold runs split into two clusters**.

## Related rules and decisions

- Repository rules: [CLAUDE.md](../CLAUDE.en.md) §5-8 (numbers are never copied by hand; tables and charts are generated from result files).
- Decisions: [ADR-028](adr/028-phase4-pg-settings-and-reproducibility.en.md), [ADR-030](adr/030-reproducibility-and-pg-settings-revisited.en.md)
