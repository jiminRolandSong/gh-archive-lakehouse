# Phases 5 and 6, second round: results and root causes (2026-12-26)

[한국어](phase5-6-second-round-results.md) · English

## Summary

- **Sorting took the one-repo query on M from 1.56 s to 0.05 s cold and from 0.28 s to 0.02 s warm** (E3). The row groups that had to be read dropped from 167 to 7.
- **The first round's "small files were faster" was mostly an effect of row group count** (E2a). Keeping 1 file per day and only splitting it into 24 row groups made S 1.5–2.2× faster; on M the effect almost disappeared.
- **At one month (L) the order changes.** DuckDB was fastest in 31 of 32 cells on S and M, but on L cold, Athena was 1.8–3.3× faster on Q1, Q3, Q6 and Q7a.
- **What PostgreSQL indexes did depended on scale.** The prediction "at least 1.3× faster on Q5 and Q6" held in 1 of 4 cells on M and in all 4 on L. On M, Q5 warm was 1.8× slower with the index.
- **Reproducibility failed in 18 of 184 cells (about 10%)**, much better than the first round (48 of 100).
- The judgment rules and predictions were merged before measuring, in the [pre-registration file](../bench/preregistration/2026-12-26.md) (Korean). Predictions that missed are listed below as they are.

The official tables and charts are generated from the result files: [phase5_layout.md](../bench/report/output/second_round/phase5_layout.md) and [phase6_engines.md](../bench/report/output/second_round/phase6_engines.md) in `bench/report/output/second_round/` (Korean).
Numbers in this document are copied from those tables and the evidence files named below. First-round results stay in the [phase 5](phase5-layout-results.en.md) and [phase 6](phase6-engine-results.en.md) documents.

## What was run

One session on an EC2 m7i.xlarge (4 vCPU, 16 GB, gp3 100 GB, 125 MB/s), measured at commit `156f6ad` (the commit that contains the pre-registration file).

| Round | Used for | Start (UTC) |
|---|---|---|
| Round 1 | Warm-up. Not used for the check or the tables | 12-25 14:03 |
| Round 2 | Reproducibility check, direction confirmation | 12-25 17:32 |
| Round 3 | Reproducibility check, direction confirmation, **values in the tables** | 12-25 21:00 |

- Scales: S = one day (117 MB), M = 7 days (795 MB), L = 30 days (3.51 GB, 118.82M rows).
- No cell was stopped or dropped, and none went "over 10 minutes".
- Logs and the list of result files per round: `bench/results/ec2_session_20261225/`.

## Consistency and reproducibility

- **Consistency:** **0 invalid** across 24 (scale, query) pairs in all three rounds. Every engine returned the same row counts and hashes, L included.
- **Reproducibility:** 18 of 184 cells failed between rounds 2 and 3 (`repro_20261226T003308Z.jsonl`): Athena 11/52, DuckDB 4/88, PostgreSQL 3/44.
  Failures did not exceed 46 cells, so, as fixed in advance, no diagnostic round 4 was run.
- **The slow first round seen in the first-round session did not appear this time.** The median per-cell ratio of round 1 to round 2 is 1.000 for DuckDB, 0.996 for PostgreSQL and 0.986 for Athena.
  So the better reproducibility can't be credited to the warm-up round. Comparisons that include round 1 fail in similar numbers: 21 cells (rounds 1 and 2) and 15 cells (rounds 1 and 3). The cause of the earlier effect is still unknown.

## Predictions and results

| Comparison | Prediction before measuring | Result | Correct? |
|---|---|---|---|
| E3 sorting | At least 1.3× faster on M, cold and warm | Cold 0.03×, warm 0.06× | Yes |
| E2a row group count | 24 is faster on S; small or no difference on M | S 0.45–0.67×, M 0.90–1.09× | Yes |
| E2b file count | Within 1.3× | 0.84–0.91× (small files slightly faster) | Yes |
| E1 partitioning | Athena time the same with about 10× the scan on M; DuckDB M cold slower without partitions | Scan 9.9×, DuckDB M cold 2.59× | Yes |
| E4 2 vs 7 columns | 2 columns faster in every cell | Faster in all 12 cells | Yes |
| E5 bronze JSON | At least 10× slower | 52–338× | Yes |
| Engines S, M | DuckDB fastest in every cell | 31 of 32 cells. On M Q6 warm the PG index is faster | **Missed (1 cell)** |
| Engines S, M | M Q1 and Q3 within 1.3× of Athena | 1.07–1.21× by the table values (round 3). Q3 warm was 1.41× in round 2 | Yes (by the table values) |
| Engines L | Athena faster on cold Q1, Q3, Q7a | Direction confirmed for all three | Yes |
| Engines L | DuckDB fastest on Q2, Q4, Q5, Q6, Q7b | Held for Q4 and Q5 cold and warm, and Q7b warm only. Q6 cold went to Athena and Q6 warm to the PG index. Q2 cold and warm and Q7b cold are not confirmed either way | **Missed** |
| PG index Q5, Q6 | At least 1.3× faster on M and L | All 4 cells on L; only Q6 warm on M | **Missed on M** |
| PG index Q1 | Slower than the heap on M cold | 37.5 s → 228.7 s (6.1× slower) | Yes |
| PG index Q1 | Over 10 minutes on L cold | 196 s, same as the heap | **Missed** |
| PG heap M → L | Q5 and Q6 warm grow by more than 4.3× | 1.7× for Q5 and 4.3× for Q6 by the table values. Both cells are unstable | **Missed** (explained below) |
| Reproducibility | At most a quarter fail | About 10% | Yes |

## Layout experiments

### E3: sorting by `repo_id` (Q6 one repo, DuckDB)

| Scale | Mode | Unsorted (`silver_day_rg24`) | Sorted (`silver_day_sorted`) | Ratio |
|---|---|---|---|---|
| S | Cold | 0.118 s | 0.041 s | 0.35× |
| S | Warm | 0.047 s | 0.009 s | No difference (within 0.05 s) |
| M | Cold | 1.563 s | 0.054 s | 0.03× |
| M | Warm | 0.278 s | 0.016 s | 0.06× |

Both tables were built by the same script with the same settings. Only the row order differs.

Cause (per-row-group `repo_id` min/max in `files_silver_day_rg24_m_*` and `files_silver_day_sorted_m_*`):
- Unsorted, the repo falls inside the range of **all 167 row groups**. Nothing can be skipped.
- Sorted, only **7** match (one per day). Those 7 are 26.3 MB compressed, about 6% of the 414.8 MB table.
- Sorting also shrinks the table (M 765.7 MB → 414.8 MB). Equal values sit next to each other, so `repo_id` (92.4 → 19.4 MB) and `repo_name` (223.1 → 84.2 MB) compress well.
  The times above are therefore the whole effect of sorting: skipping plus smaller data.

Note: only a query that filters on `repo_id` was measured. Queries that filter on other columns, and the cost of writing sorted data, were not.

### E2a and E2b: separating row group count from file count (Q1–Q3, DuckDB)

In the first round, 24 hourly files beat 1 daily file, but file count and row group count changed together, so the cause couldn't be separated. This time a table in between was added (`silver_day_rg24`: 1 file, 24 row groups).

| Comparison | What changes | S | M |
|---|---|---|---|
| E2a `silver_day` → `silver_day_rg24` | 1 → 24 row groups | **0.45–0.67×** | 0.90–1.09× |
| E2b `silver_day_rg24` → `silver_hourly` | 1 → 24 files | 0.84–0.89× | 0.84–0.91× |

- **Most of the speedup on S comes from row group count.** DuckDB hands work to threads by row group. The daily file on S has 1 row group and can't be split; with 24, all 4 vCPUs are used. M already has 7 files to split, so there is almost no effect.
- **The other cause given in the first round, dictionary encoding falling back and making columns larger, is not the main one.** `rg24` has a smaller uncompressed size on M too (`repo_id` 211.4 → 133.5 MB). If that were the main cause, M should also have become faster, but Q1 shows no difference.
- **Having more files did not slow anything down.** With 24 per day, 168 in total on M, queries were 9–16% faster. I attribute this to `silver_hourly` being smaller (M 765.7 → 579.0 MB). This says nothing about far larger file counts.
- Conditions: Athena wrote `silver_day` and `silver_hourly`; PyIceberg wrote `silver_day_rg24`. Each `silver_hourly` file holds one hour, so its rows are also grouped by time.

### E1, E4, E5: first-round conclusions checked

- **E1 (Q5):** without partitions, Athena's time shows no difference and the M scan goes from 26.6 MB to 262.6 MB (9.9×). DuckDB on M gets slower: cold 0.68 → 1.76 s (2.59×), warm 0.52 → 0.68 s (1.32×). These DuckDB M cells were unstable in the first round and are stable now.
- **E4 (Q7a → Q7b):** reading only two columns is faster on L too. Athena's L scan drops from 3,514.8 MB to 430.3 MB, so the query costs $0.0020 instead of $0.0160.
- **E5 (Q4):** parsing JSON every time is 52–74× slower on S and 284–338× slower on M. The baseline is only 0.01–0.05 s, which inflates the ratio. The absolute difference on M cold is 17.5 s.

## Engine comparison

### S and M: same as the first round

DuckDB was fastest in 31 of 32 cells. As in the first round, its gap to Athena on M Q1 and Q3 did not exceed 1.3× in both rounds, so no direction is confirmed there.
The exception is PostgreSQL on **M Q6 warm**, which the first round didn't measure. The index took 0.121 s against DuckDB's 0.345 s (direction confirmed, 2.67–2.85×).
To find one repo's 40 thousand rows, a B-tree goes straight to their locations, while unsorted Parquet has to be read in every row group. DuckDB on sorted Parquet ran the same query in 0.016 s (E3).

### L: Athena is faster on heavy queries

| Query | DuckDB cold | Athena cold | DuckDB warm | Athena warm | Conclusion |
|---|---|---|---|---|---|
| Q1 | 18.8 s | 5.8 s | 18.3 s | 6.1 s | Athena (confirmed cold and warm) |
| Q2 | 5.9 s | 4.8 s | 5.3 s | 5.0 s | Not confirmed |
| Q3 | 16.9 s | 7.2 s | 14.2 s | 8.1 s | Athena (confirmed cold and warm) |
| Q4 | 0.10 s | 1.7 s | 0.05 s | 1.7 s | DuckDB (confirmed cold and warm) |
| Q5 | 0.69 s | 1.9 s | 0.53 s | 2.0 s | DuckDB (confirmed cold and warm) |
| Q6 | 7.1 s | 2.6 s | 1.3 s | 3.0 s | Cold: Athena. Warm: PG index, 0.30 s (both confirmed) |
| Q7a | 26.6 s | 9.1 s | 9.4 s | 8.9 s | Cold: Athena (confirmed). Warm: no difference |
| Q7b | 2.7 s | 2.6 s | 0.75 s | 2.1 s | Cold: no difference. Warm: DuckDB (confirmed) |

The cause differs by query.
- **Q6 and Q7a cold are limited by disk speed.** Q7a reads 3,515 MB, and Q6 reads the four columns it needs, 1,002 MB. Divided by the disk limit (125 MiB/s, about 131 MB/s), that is 26.8 s and 7.6 s, close to the measured 26.6 s and 7.1 s. Warm, with the data in memory, they drop to 9.4 s and 1.3 s.
- **Q1 is limited by CPU, not disk.** Cold (18.8 s) and warm (18.3 s) are almost the same. The pre-registration said cold Q1 would be disk-bound too: the direction was right but the reason was wrong. Q3 is also mostly compute, at 14.2 s warm.
- **Athena's time grows less as data grows.** From M to L there are 4.27× the rows, while Q1 warm grows 4.9× on DuckDB (3.7 → 18.3 s) and 1.5× on Athena (4.0 → 6.1 s). I attribute this to many servers sharing the read, but the server count isn't visible.
- **DuckDB still wins small lookups on L.** Q4 and Q5 read little even as the data grows. Thanks to partitioning, Q5 reads 1 file out of 30.

Condition: L is 3.51 GB of Parquet, which fits in memory (16 GB). These results don't answer "data larger than memory".

### Cost

- On L, one Athena run costs $0.0160 for Q7a (reads everything) and $0.0046 for Q1. DuckDB, charged only for its run time, costs $0.0005–0.0015.
- **The break-even point for an always-on EC2 goes down as data grows.** Q7a needs 57 runs per hour on M and 13 on L. Q3 goes from 106 to 24.
  The assumptions are the same as in the first round (gp3 50 GB, `bench/config/breakeven.toml`). The measurement server had 100 GB so that it could also hold PostgreSQL.

## PostgreSQL

### Why the indexes helped less than expected on M

| Query | Mode | M heap → index | L heap → index |
|---|---|---|---|
| Q5 (one day, BRIN) | Cold | 26.8 → 22.6 s | 110.4 → 21.3 s |
| Q5 | Warm | 3.4 → **6.1 s** | 5.7 → 2.9 s (heap unstable, direction confirmed) |
| Q6 (one repo, B-tree) | Cold | 24.5 → 24.3 s | 107.7 → 58.4 s |
| Q6 | Warm | 0.78 → 0.12 s | 3.3 → 0.30 s (heap unstable, direction confirmed) |

From the execution plans (`explain_pg_q5_*`, `explain_pg_q6_*`, 2026-12-26):
- **M Q5 warm is slower because parallelism disappeared.** On the heap, 4 workers share the read and each sorts in memory. With the index, the planner expected little to read and chose a serial plan, which sorted 3.93M rows alone and spilled to disk (external merge, 162 MB).
  The read itself took only 0.6 s, but it was 5.7 s by the end of the sort. On L the planner chose a parallel plan with the index too, and it beat the heap.
- **Cold, an index reads 8 KB blocks scattered over the table.** L Q6 read about 177,000 blocks in 58.4 s, about 3,000 per second, which equals the disk setting (3,000 IOPS).
  M Q6 needs about 39,000, but its Index Scan reads them one after another and reached only about 1,600 per second. The heap is read in order from start to end and is limited by throughput (125 MB/s).
  On M the two approaches happened to take about the same time (24 s); on L, with a heap 4.3× larger, they separated. The read rates are calculated from block counts and times.
- **A 0.48 MB BRIN index alone made the one-day query on L 5× faster.** The heap is stored in time order, so only about 59,000 blocks for that day are read. The whole heap is 1.74M blocks.

### Q1: on L the planner did not walk the B-tree

On M, as in the first round, the planner walked the whole `repo_id` B-tree and took 228.7 s cold (heap 37.5 s). That is why I expected L to exceed 10 minutes.
On L the planner instead **ignored the index**, chose the same parallel sequential read as the heap, and finished in 196 s (`explain_pg_q1_silver_day_l_index_*`).
Same query, same settings: the plan changed as the data grew. The first-round conclusion "the index makes Q1 slower" holds only at M size.

### On the L heap, the previous query decides the warm time

Q5 and Q6 warm on the L heap took either about 3–6 s or about 40–47 s for the same query. Putting all repeats from the three rounds in execution order separates them without exception.

| Query that ran just before | Q5 warm | Q6 warm |
|---|---|---|
| Q1 | 41.6–46.7 s (5 runs) | 39.5–44.8 s (7 runs) |
| Q5 or Q6 | 5.4–5.7 s (9 runs) | 3.3 s (7 runs) |

- Q1 writes about 6.3 GB of temporary files while sorting (`temp written` 771,709 blocks in the plan). The 14.2 GB heap barely fits in 16 GB of memory, so I believe these files push the heap out of memory, and the next query has to read it from disk again.
  How much was pushed out was not measured directly.
- On the indexed table, Q5 and Q6 warm are steady regardless of the previous query (Q5 2.8–2.9 s, Q6 0.29–0.31 s). They need few blocks, so there is almost nothing to read again.
- The medians of these two heap cells therefore depend on how many times the shuffled order put them after Q1. They are marked unstable, and I draw no conclusion about "how many times slower from M to L".
- In production, this can look like a lookup that normally takes 3 s and takes 40 s only right after a batch job.

## What changed from the first-round conclusions

| Written in the first round | Second-round result |
|---|---|
| The daily file is slow for two reasons: encoding and units of parallel work | The main cause is units of parallel work (row group count) |
| DuckDB is fastest in every cell | The PG index wins one cell even on S and M, and Athena is faster on heavy queries on L |
| The index makes Q1 6× slower | Only on M. On L the planner picks another plan |
| The first round on a new EC2 is 6–11% slower | Did not appear in this session |

## Limitations

- One EC2, one session. Athena's server count is unknown, and 3 of 8 Athena L cold cells are unstable.
- Data larger than memory was not measured on DuckDB.
- E3 was measured only with Q6, DuckDB, S and M. The cost of sorting, and of keeping data sorted every day, was not measured.
- PostgreSQL on L was measured only on Q1, Q5 and Q6.
- L index Q1 warm differed between round 2 (169 s) and round 3 (191 s); the cause was not checked.

## Regenerating the reports

```bash
make report ARGS="--since 20261225T140343Z --rounds bench/results/ec2_session_20261225/r2.txt bench/results/ec2_session_20261225/r3.txt --out bench/report/output/second_round"
```

## Related rules and decisions

- Repository rules: [CLAUDE.en.md](../CLAUDE.en.md) §5 (benchmark rules)
- Decisions: [ADR-033](adr/033-second-round-preregistration.en.md), [ADR-032](adr/032-direction-only-conclusions.en.md), [ADR-028](adr/028-phase4-pg-settings-and-reproducibility.en.md), [ADR-013](adr/013-experiment-scope.en.md)
