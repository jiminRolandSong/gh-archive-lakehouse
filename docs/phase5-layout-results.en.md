# Phase 5: Layout experiment results and root-cause analysis (2026-12-06)

[한국어](phase5-layout-results.md) · English

> These are first-round results. The [second round](phase5-6-second-round-results.en.md) adds the L scale, sorting (E3) and a row group control, and lists the conclusions that changed.

## Summary

- **Removing partitions kept Athena's time the same but made bytes scanned (= cost) about 10×** (one-day query on M, 26.6 MB → 262.6 MB).
- **Reading 2 columns cut Athena's scan to exactly those 2 columns' compressed size** (S 116.6 MB → 13.9 MB). Time dropped less (to 1/3–1/5) because of a fixed cost per query.
- **A daily file with the whole day in one row group was slower than 24 hourly files** (S, DuckDB Q2 0.44 s → 0.26 s). The cause was not the file count: in that one row group some columns lost dictionary encoding and grew, and there was only one unit of parallel work.
- **Parsing bronze JSON every time made Q4 45–280× slower.**
- Caveat: 48 of 100 cells were unstable in the reproducibility check. Conclusions come only from stable cells and direction-confirmed cells (see "Reproducibility").

Results of measuring the same engine while changing only how the Iceberg table is stored, and an explanation of **why** the differences appear.
The official tables and charts are generated from result files by `bench/report/output/phase5_layout.md` (the report itself is in Korean).
The numbers in this document are taken from that report and from the result and evidence files named below.
This is a translation of the Korean original; if the two differ, the Korean version is the source.

## What was compared

| Experiment | Baseline → variant | Query | Engines | Principle |
|---|---|---|---|---|
| E1 | `silver_day` (day partitions) → `silver_nopart` (no partitions) | Q5 one day | DuckDB, Athena | Partition pruning |
| E2 | `silver_day` (1 file per partition) → `silver_hourly` (INSERT every hour, 24 per day) | Q1–Q3 | DuckDB | Small files |
| E4 | `silver_day` Q7a (all 7 columns) → Q7b (2 columns) | Q7a, Q7b | DuckDB, Athena | Columnar storage |
| E5 | `silver_day` Q4 (typed columns) → `bronze_day` Q4 (JSON parsing) | Q4 | DuckDB | Cost of semi-structured storage |

Scales: S (07-22, one day) and M (07-20 to 07-26). Variant tables are copied from `silver_day`, so they hold the same rows (only `bronze_day` comes from the production bronze table and has 12 more rows, before deduplication).
How each table was built: `bench/layouts/<layout>/README.md`.

## What was run
Phases 5 and 6 were measured together in one EC2 m7i.xlarge session (2026-12-06 02:31–07:50 UTC, `bench/ec2/`).
The session log and the run_id lists per round are in `bench/results/ec2_session_20261206/` (`r1.txt`, `r2.txt`, `r3.txt`).

| Round | Purpose | First run_id |
|---|---|---|
| Round 1 | Official measurement, one side of the reproducibility check | `20261206T023933Z` |
| Round 2 | Official measurement, **values used in the tables** | `20261206T035222Z` |
| Round 3 | Diagnostics only (to find why round 1 was slow). Not used in tables or the check | `20261206T061858Z` |

Round 3's purpose was fixed before running it: the check stays round 1 vs round 2, tables use round 2, and round 3 comparisons are not written as check files.
That is why the report is built with `make report ARGS="--until 20261206T061858Z"`.

## Consistency
Across all three rounds and the direct S3 reads, there were **0 invalid cells** (`consistency_20261206T061126Z.jsonl`, and `consistency_20261206T072929Z.jsonl` after round 3).
E5's `duckdb/bronze_day` Q4 has the same hash as `duckdb/silver_day` and Athena at both S and M, and M also matches the Snowflake baseline.
The side that parses JSON and the side that reads pre-flattened data gave the same answer, so the E5 time comparison is valid.

## Reproducibility
Round 1 vs round 2: **48 of 100 cells failed** (`repro_20261206T050418Z.jsonl`). By engine: DuckDB 30/52, Athena 11/36, PG 7/12.
That is much worse than phase 4 (38/44 passed). Failed cells are marked **unstable** in the tables, and no conclusion is drawn from them (ADR-030).

The failures look different per engine.
- **DuckDB and PG: round 1 was consistently slower.** The median of the per-cell ratio (round 1 / round 2) was 1.107 for DuckDB and 1.061 for PG. It was not random noise; the whole of round 1 was about 6–11% slower.
- **Athena: noise with no direction** (median ratio 1.000). It is serverless, so each run uses different servers, the same pattern as in phase 4.

What was checked to find why round 1 was slow:
- `sar` `%steal` over the same period was 0.00 throughout (`sar_cpu_20261206.txt`). No sign of other VMs taking CPU.
- `journalctl` showed only the measurement scripts' `sudo`, and the PG log only small checkpoints (`pg_bg_activity.log`).
- PG index Q1 and Q2 **cold**, which read from disk, passed with about 2% difference between rounds. The slowdown was on the CPU/memory side, not the disk.
- **Diagnostic round 3**: round 2 vs round 3 failed 17 of 100 cells; round 1 vs round 3 failed 45 (`diagnostic_repro_r2_r3_20261206.txt`, `diagnostic_repro_r1_r3_20261206.txt`).
  Of the 17 failures between rounds 2 and 3, 9 were Athena, 4 were PG index (round 3 about 10–13% slower), and 4 were DuckDB, 3 of them just over 5%.
  Round 1 alone was the odd one out.

The cause was never confirmed. The remaining candidates are host-side changes in CPU clock (turbo) or memory bandwidth, which can't be seen from inside the VM.
Summary: in this environment, round-to-round variation **can reach 5–13%**. So the conclusions below are drawn from cells **without the unstable mark**.
For unstable cells, only "which side is faster" is concluded, and only when the **direction is confirmed** (ADR-032): the ratio is at least 1.3× (or at most 1/1.3) in the same direction in all three rounds.
Even then, the size ("how many times") is not a conclusion; it is reported as a per-round range. The 5% threshold and the 48/100 verdict are not changed (ADR-032 decision 2).

## Storage facts (checked before measuring, the basis for conclusions)
Evidence files: `bench/results/files_*_s_20261206T0147*.jsonl` (S), `files_*_m_*.jsonl` (M, EC2), `explain_duckdb_*.jsonl`.

1. **The silver Parquet files written by Athena (Trino) have a single row group.** One `silver_day` S file = one row group = 3,927,554 rows, `created_at` range 00:00:00–23:59:57.
   Inside the file there is no unit that a date or time filter can skip.
2. **Rows are not in time order.** `bronze_day` S has 4 row groups of about 128 MB each, and all 4 have a `created_at` range covering the whole day.
   For the same reason, each one-hour INSERT that built `silver_hourly` scanned almost the whole daily `silver_day` file (about 109 MB each time).
3. **`silver_hourly` holds the same rows but is smaller** (S 84.0 MB vs 116.6 MB, M 579 MB vs 795 MB). Per column, `silver_day`'s `actor_login`, `repo_id` and `actor_id`
   have PLAIN mixed into their encoding lists, with uncompressed sizes of 56.5 / 30.0 / 29.2 MB, while `silver_hourly` uses only dictionary encoding at 18.9 / 15.9 / 13.6 MB.
   We believe that with 3.92M rows in one row group, the number of distinct values exceeded the dictionary size limit and the writer switched to PLAIN partway (the writer's actual limit was not checked).
4. **`silver_nopart` M is 4 files (207–228 MB), 873 MB**, larger than `silver_day` M (7 files, 795 MB). At S it is essentially the same as `silver_day` S (only one day).

## E1 Partitioned vs not partitioned (Q5)
| Engine | Scale | Result (variant / baseline) | Mark |
|---|---|---|---|
| Athena | M cold | Time **no difference** (2.16 → 2.38 s, 1.10×), **scan 26.6 → 262.6 MB (9.9×)** | none |
| Athena | M warm, S | Time no difference, scan at S 26.6 → 33.0 MB | unstable |
| DuckDB | M | cold 0.61 → 1.96 s (3.23×), warm 0.44 → 0.61 s (1.41×) | unstable |
| DuckDB | S | No difference (only one day, so the tables are the same) | unstable |

**Conclusion (cells without the unstable mark):** removing partitions in Athena **keeps the time the same but makes bytes scanned about 10×**. Athena bills by bytes scanned,
so **query cost becomes about 10×**. Looking only at time misses the value of partitioning.

**Direction confirmed (unstable cells, ADR-032):** DuckDB M cold is slower without partitions (3.11–3.31× per round). M warm (1.24–1.41×) is not confirmed because one round was below 1.3×.

Why:
- With partitions, the engine reads only the partition values in the Iceberg manifest and opens just the one file for that day out of seven (DuckDB profile: 1 file read).
- Without partitions, it opens all 4 files (DuckDB profile: 4 files read, same 3,927,554 rows emitted). Each file's `created_at` range covers the whole week,
  so the per-column lower/upper bounds in the manifest can't skip anything either, and the row groups inside each file also cover full days (facts 1 and 2).
- Athena's 262.6 MB is the `created_at` column plus the result columns read from all 4 files. We believe the time stayed the same because Athena split the files across several servers
  and processed 10× the bytes in the same time (the number of servers can't be seen).
- DuckDB reads from one EC2 disk (gp3, 125 MB/s), so on cold runs the byte difference turns directly into a time difference.

Evidence: bytes scanned in Athena result rows, `explain_duckdb_silver_day_m_*`, `explain_duckdb_silver_nopart_m_*`, `files_silver_nopart_m_*`.

## E2 Small files (Q1–Q3)
| Scale | Result (small files / large file, DuckDB) | Mark |
|---|---|---|
| S | Q2 cold 0.44 → 0.26 s (0.58×), warm 0.30 → 0.17 s (0.55×) | none |
| S | Q1 0.58×, Q3 0.39–0.40× | unstable |
| M | Q1, Q2 cold no difference, Q2 warm 0.94×, Q3 0.81–0.84× | unstable |

**Conclusion (cells without the unstable mark):** for this table, **small files written every hour (24 per day) were faster than one daily file** (S Q2 about 0.55–0.58×).
That is the opposite of the general rule that "many small files are slow".

**Direction confirmed (unstable cells, ADR-032):** S Q1 (0.58–0.59× per round) and Q3 (0.39–0.40×) are also faster with small files. At M no cell is confirmed (the difference shrinks or disappears).

Why (two effects combine):
1. **The small-file side has fewer bytes** (fact 3). In `silver_day`, with 3.92M rows of one day in a single row group, `actor_login`, `repo_id` and `actor_id`
   switched from dictionary to PLAIN encoding, so the same columns are 2–2.2× larger. That much more has to be read and decoded.
2. **There are units to read in parallel.** DuckDB splits work across threads by row group. `silver_day` S has 1 row group, so effectively one thread does the scan;
   `silver_hourly` S has 24, so all 4 vCPUs are used. At M, `silver_day` also has 7 row groups (7 files), so most of this advantage disappears.
   The smaller difference at M fits this explanation.
3. The cost of opening files (168 at M) was hidden by the two effects above at this scale.

Point 2 is inferred from the measurements and row group counts. Per-thread work was not measured separately.

Evidence: `files_silver_day_*`, `files_silver_hourly_*` (row group counts, per-column sizes and encodings), files read in the profiles (S 24, M 168).

## E4 All columns vs two columns (Q7a vs Q7b)
| Engine | Scale | Result (two columns / all columns) | Scan | Mark |
|---|---|---|---|---|
| Athena | S cold, warm | 0.31×, 0.41× | 116.6 → 13.9 MB | none |
| Athena | M cold | 0.18× (9.56 → 1.70 s) | 794.9 → 96.3 MB | none |
| Athena | M warm | 0.20× | same | unstable |
| DuckDB | S, M | 0.09–0.13× | - | unstable |

**Conclusion:** reading only the two columns needed makes Athena **scan about 1/8 and take 1/3–1/5 of the time**. Cost also drops to about 1/8, in proportion to the scan.
DuckDB is also faster with two columns (direction confirmed for S and M, cold and warm, 0.05–0.13× per round). Athena M warm is also direction confirmed (0.20–0.31×).

Why: Parquet stores each column separately (column chunks). A query that uses two columns reads only those two columns' chunks.
At S, the columns Q7b uses, `repo_id` (13.56 MB compressed) and `event_type` (0.38 MB), add up to 13.94 MB, matching Athena's 13.9 MB scan.
Q7a's 116.6 MB also equals the sum of the seven columns' compressed sizes (116.62 MB) (per-column sizes in `files_silver_day_s_*`).
Time does not shrink as much as bytes because of the fixed cost of every query (Athena planning and startup about 1 s; even `q4`, which reads almost nothing, takes 1.3 s).

Note: the five DuckDB M Q7b cold values ranged 0.235–0.726 s in two clusters. The round 3 median was 0.252 s. The way the cold state is made (dropping the page cache)
may not have worked the same way every time. This cell is not used for conclusions.

## E5 silver typed columns vs bronze JSON (Q4)
| Scale | Result (bronze / silver, DuckDB) | Mark |
|---|---|---|
| S cold | 0.058 → 2.59 s (**45×**) | none |
| M cold | 0.064 → 17.9 s (**280×**) | none |
| S, M warm | 77×, 276× | unstable, direction confirmed (74–86×, 276–285× per round) |

**Conclusion:** parsing bronze JSON every time to count labels is **45–280× slower than reading the pre-flattened silver table**. When the data grows 7×, the gap grows too.

Why:
- silver reads only a small pre-flattened table with one row per label (`silver_pr_labels` S 4,542 rows, 0.1 MB; M 0.7 MB).
- In bronze, even though the `event_type = 'PullRequestEvent'` filter is pushed down into the scan (profile Filters), the `payload` column of the remaining rows still has to be read.
  `payload` is the largest column in bronze (S 252.7 MB compressed, 788.2 MB uncompressed). Parsing that string as JSON and expanding the label array adds CPU work.
- bronze M is 3.03 GB with 28 row groups. With 7× the data, the bytes to read and the strings to parse grow together, so the gap is larger than at S.
- The silver side runs in about 0.06 s, which is mostly fixed query cost. So the ratio comes out large; the absolute difference (S 2.5 s, M 17.8 s) is the more honest size.

Evidence: `explain_duckdb_bronze_day_*` (scanned columns `created_at`, `repo`, `payload`; 7 files read), `files_bronze_day_*`.

## Results that differed from expectations
- **E1: ADR-031 expected that even without partitions, in-file statistics could skip dates.** That hardly holds (facts 1 and 2).
- **E2: the small-file side actually has fewer bytes** (fact 3). Explaining it only with "many small files are slow" is wrong.
- **In DuckDB 1.5.5, the `iceberg_scan` profile's `operator_rows_scanned` is exactly 18× the real row count** (it is correct for `read_parquet`). It is not used as evidence; `operator_cardinality` is used instead.
  The query-level `total_bytes_read` also showed 36 KB for a query that read a 117 MB file, so it is not used either.
- **E1: removing partitions did not change Athena's time.** The difference showed up in bytes scanned (= cost, about 10×), not in time.
- **E2: the small-file side was faster.** One row group holding a whole day lost the dictionary encoding and the units of parallel work, which cost more than the small files did.
- **Reproducibility was worse than in phase 4** (48/100 failed). Only round 1 was 6–11% slower, and the cause could not be confirmed from inside the VM.

## Decision rules (ADR-032)
- For unstable cells, a direction is concluded only when all three rounds differ by more than 1.3× in the same direction. This rule was made after seeing the results, so it is not used for size conclusions.
- The 5% reproducibility threshold and the 48/100 verdict stay as they are. Changing them requires a new ADR before the second-round measurements.
- Report: `make report ARGS="--until 20261206T061858Z --rounds bench/results/ec2_session_20261206/r1.txt bench/results/ec2_session_20261206/r2.txt bench/results/ec2_session_20261206/r3.txt"`

## Limitations
- The variant tables come from one writer configuration (Parquet written by Athena). With a different writer (row group size, dictionary limit), E1 and E2 could turn out differently.
- DuckDB results come from one EC2 instance (4 vCPU, gp3 125 MB/s). With a faster disk or more cores, the sizes in E1 and E2 would change.
- E3 (sorting) and the L scale are in the second round and were not measured (ADR-015). Fact 2 (rows not in time order) is the problem E3 addresses.

## Related rules and decisions

- Repository rules: [CLAUDE.md](../CLAUDE.en.md) §1 (the goal is to explain causes), §5-8 (tables and charts are generated from result files), §5-9 (layout experiments fix the engine).
- Decisions: [ADR-013](adr/013-experiment-scope.en.md), [ADR-031](adr/031-phase5-layout-experiments.en.md), [ADR-032](adr/032-direction-only-conclusions.en.md)
