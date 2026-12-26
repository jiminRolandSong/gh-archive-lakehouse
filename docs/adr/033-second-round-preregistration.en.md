# ADR-033: Second-round measurements start with judgment rules fixed in advance (pre-registration)

[한국어](033-second-round-preregistration.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-12-25)
- Supplements: ADR-030 (rounds, reproducibility check), ADR-032 Decision 2 ("to change the thresholds, use a new ADR before the second round"), ADR-013 (E2, E3), ADR-015 (first- and second-round scope)
- Evidence: `docs/phase5-layout-results.en.md` "Reproducibility" and "E2", `docs/phase6-engine-results.en.md`, `docs/phase7-reproduction.en.md`

## Background
Three problems from the first-round measurements (2026-12-06 EC2 session):
1. **One judgment rule was made after seeing the results.** The reproducibility check failed 48 of 100 cells, and the "direction confirmed" rule (ADR-032) was made after that.
   The rule itself is conservative, but a rule made after seeing results is hard for readers to trust.
2. **The first round on a new EC2 is slow, and the cause is unknown.** Round 1 was 6–11% slower overall for DuckDB and PG.
   In the clean EC2 reproduction, the new round 1 mostly matched the previous round 1 (19 of 100 cells failed) but not the previous round 2 (47 failed).
3. **E2 changed file count and row group count together.** The daily file had 1 row group, so dictionary encoding fell back and there was no unit to parallelize over.
   The result "small files were faster" can't be separated into an effect of file count versus row group count.

The second round (E3 sorting, L scale, PG on all queries) starts with these three settled **before measuring**.

## Decision 1: Merge a pre-registration file before measuring
- Before creating the EC2, merge `bench/preregistration/<session date>.md` by PR. Contents:
  - The cells to measure (experiment, engine, scale, query), number of rounds, which round goes in the tables, judgment rules (thresholds, direction-confirmed condition)
  - For each experiment, the **expected direction and why** (e.g. E3 Q6: the sorted side is faster because fewer files or row groups are read)
  - The condition for adding a diagnostic round, and what that round is used for
  - The time and disk limits at which the PG L load is stopped (open item in §8 of the design document)
- A result row counts as official only if its `git_sha` is the commit that added this file or a later one.
- If a result goes against the expectation, it is written as is. Changing a rule after seeing results takes a new ADR, and results under both the changed and the original rule are written together.

## Decision 2: Measure 3 rounds, with round 1 declared a warm-up round in advance
| Round | Used for |
|---|---|
| Round 1 | Warm-up. Kept in the result files, not used for the reproducibility check, the tables or direction confirmation |
| Round 2 | Reproducibility check, direction confirmation |
| Round 3 | Reproducibility check, direction confirmation, **values in the tables** |

- The consistency check (row count, result hash) also runs on round 1. Only its times are discarded; wrong answers are not excused.
- Why: the slow first round appeared in two sessions. Declaring it a "discarded round" before measuring is not picking after seeing results.
- Cost: the EC2 time spent on rounds is about 1.5× that of 2 rounds.
- Rejected: using all 3 rounds for the check (the unexplained round-1 effect would fill the check again), keeping 2 rounds (repeats the first-round problem).

## Decision 3: The reproducibility thresholds and the direction-confirmed rule stay unchanged
- Local 5%, Athena 15%; short queries pass if the difference is 0.05 s / 0.5 s or less (ADR-028).
- For unstable cells, a direction conclusion is written only if every round used for the check (rounds 2 and 3) differs by at least 1.3× in the same direction (ADR-032). In the second round this is a pre-registered rule.
- Why: it is the same standard as the first round, so the results can be compared. Variation is first reduced with Decision 2; if many cells still fail, that is written as a limitation.
- Rejected: raising local only to 10% (this would fit the standard to the 5–13% variation seen in the first round).

## Decision 4: Add a row-group-controlled variant, `silver_day_rg24`, to E2
- One daily file with about 24 row groups inside. Measured with DuckDB × S and M × the same queries as first-round E2 (Q1–Q3).
- How to read it:
  - `silver_day` → `silver_day_rg24`: same file count, different row group count.
  - `silver_day_rg24` → `silver_hourly`: similar row group count, different file count.
- **Athena can't build it.** Athena accepts only a predefined list of Iceberg table properties, and row group size isn't in it ([AWS docs](https://docs.aws.amazon.com/athena/latest/ug/querying-iceberg-creating-tables.html), checked 2026-12-25).
  So it is built the same way as the E3 sorted table (ADR-013): DuckDB → PyIceberg. Actual behavior is checked in the preparation PR.
- **Caution:** the program that writes the Parquet (the writer) then also differs from `silver_day` and `silver_hourly`. Encoding and compression differences could mix into the row group effect,
  so per-column sizes and encodings are compared using `inspect_files.py` records, and any difference is written as a condition on the conclusion.
- Each `silver_hourly` file holds only one hour, so its rows are also grouped by time. That difference remains in the second comparison.
- Why: the cause part of the first-round E2 conclusion is inferred, so it is checked directly. This is approved here as an exception to CLAUDE.md §7 "no unrequested experiments".

## Decision 5: Measure L as in ADR-016 and state the memory condition per engine
- The period (07-01–30) and hardware (m7i.xlarge, 16 GB memory) don't change. Sizes are estimated as measured M × 30/7 and will be replaced with actual sizes.

| Engine | Expected size at L | Condition |
|---|---|---|
| DuckDB | Parquet about 3.4 GB (M 795 MB) | The files still fit in memory. This does not answer "data larger than memory" |
| PostgreSQL | Heap about 14 GB (M 3.28 GB) | With the OS and 4 GB of `shared_buffers` in 16 GB of memory, it **may not fit entirely**. Warm runs may also include disk reads |

- So the PG vs DuckDB difference at L may mix "does it fit in memory" with storage structure. The results document says so, and PG is checked through the disk reads in `EXPLAIN (ANALYZE, BUFFERS)`.
- The heap and index schemas together are about 29 GB, so the disk is enlarged (Decision 8).
- Larger-than-memory for DuckDB is out of scope. Seeing it would take a new ADR that changes the hardware or period, and costs more.

## Decision 6: Record more about the environment (to investigate the first-round effect)
- At the start and end of each round, record instance ID, CPU model, and `sar` CPU and disk.
- Only records that don't affect measured time are added. Even if the cause isn't found, Decision 2's handling stays.

## Decision 7: E3 is compared against `silver_day_rg24` (added in the preparation PR, 2026-12-25)
- Under ADR-013 the sorted table is written by PyIceberg while the baseline, `silver_day`, was written by Athena. Comparing them directly mixes writer and row group differences into the sorting effect.
- So the sorted table `silver_day_sorted` (sorted by `repo_id` within each day) and `silver_day_rg24` are built with the same script and the same settings, and compared on Q6. Only the row order differs.
- Each partition (day) has 1 file, so Q6 skips **row groups inside a file**, not files. The evidence is the per-row-group `repo_id` range recorded by `inspect_files.py`.
- Local trial (generated data, 3.93M rows per day, PyIceberg 0.12.0): each day came out as 1 file with 24 row groups, `silver_day_rg24` kept the source row order,
  and the sorted table had consecutive `repo_id` ranges across row groups. This is checked on the real data after the tables are built.

## Decision 8: PostgreSQL at L runs only Q1, Q5 and Q6, with a 10-minute limit per query (added 2026-12-25)
- Queries per scale: M is heap and index × all queries; **L is heap and index × Q1 (aggregation), Q5 (one day, BRIN) and Q6 (one repo, B-tree)**. This narrows ADR-015's "PG all queries and scales" at L.
- Why: index Q1 cold already took about 211 s at M, and L may not fit in memory, so queries could take hours.
  Three queries are enough to see both the change past memory size and the effect of the two indexes. Rounds get about 4 hours longer (about 14 hours with all queries; both are rough estimates from M).
- **600 s limit per query** (`bench/config/postgres.toml`). A query over the limit is stopped and the remaining repeats of that query and mode (cold or warm) are skipped. Results say "over 10 minutes" instead of a time.
  The cell counts as "over 10 minutes" even if earlier repeats finished within the limit. The limit is the same at every scale.
- **The disk grows from gp3 50 GB to 100 GB** (supplements ADR-017). The speed settings (3,000 IOPS, 125 MB/s) don't change. Rough peak use while loading:
  4 GB OS etc. + 10 GB Parquet copies + 7 GB PG M + 29 GB PG L + 11 GB CSV = about 61 GB, plus temporary sort files.
- Rejected: all queries (time), leaving PG out of L (the past-memory case couldn't be seen).

## Results (2026-12-26)
- Pre-registration file: [`bench/preregistration/2026-12-26.md`](../../bench/preregistration/2026-12-26.md) (Korean). Measured at commit `156f6ad`; session records in `bench/results/ec2_session_20261225/`.
- 0 invalid in the consistency check. Reproducibility failed in 18 of 184 cells, so no diagnostic round 4 was run. No cell went "over 10 minutes".
- **This session can't tell whether the warm-up round (Decision 2) was needed.** The slow first round did not appear (median round 1 / round 2 ratio: DuckDB 1.000, PostgreSQL 0.996).
- Different from the predictions: on M Q6 warm the PG index beat DuckDB; DuckDB was not the fastest on L Q2, Q6 and Q7b (cold); 3 of the 4 PG index cells for Q5 and Q6 on M fell short of 1.3×;
  L index Q1 cold finished within 10 minutes (196 s); PG heap warm times on L did not grow by more than 4.3× (both cells unstable).
- Full results and causes: [`docs/phase5-6-second-round-results.en.md`](../phase5-6-second-round-results.en.md)

## Related rules and decisions
- CLAUDE.md §5 benchmark rules 5 (rounds, check) and 9 (change one thing per experiment), §7 (adding experiments)
- [ADR-013](013-experiment-scope.en.md), [ADR-015](015-review-adjustments.en.md), [ADR-016](016-period-july-and-q4-definition.en.md), [ADR-017](017-benchmark-environment-ec2.en.md), [ADR-028](028-phase4-pg-settings-and-reproducibility.en.md), [ADR-030](030-reproducibility-and-pg-settings-revisited.en.md), [ADR-032](032-direction-only-conclusions.en.md)
