# ADR-030: Handling reproducibility results, PostgreSQL settings supplement, 5 cold runs (phase 4 wrap-up)

[한국어](030-reproducibility-and-pg-settings-revisited.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-12-05)
- Supplements: ADR-028 (Decision 1 PG settings, Decision 2 reproducibility thresholds), ADR-010 and CLAUDE.md §5-5 (number of cold runs)
- Evidence: `docs/phase4-repro-results.md`, `bench/results/repro_20261205T055711Z.jsonl`, `bench/results/explain_pg_q1_*_20261205T*.txt`

## Background
On 2026-12-05 the M scale was measured twice with the same settings on the benchmark EC2 (phase 4 PR 9).
- Consistency: 0 invalid in both rounds (including the Snowflake baseline).
- Reproducibility: 38 of 44 cells passed. PG 12/12, DuckDB 14/16, Athena 12/16. Every failure came from **cold (3 runs)** or **short queries of 3 s or less**.
  - Athena: not the queue time but the execution time (`engine_seconds`) occasionally jumps 1–2 s. A median of 3 moves easily.
  - DuckDB cold Q7b: splits into two clusters, about 0.25 s and 0.5–0.68 s. Dropping the OS cache succeeded every time. Cause unconfirmed.
- PG: the ADR-028 settings did not make Q1 faster. Heap Q1 warm: defaults 16.8 s vs ADR-028 22.3 s.
  In EXPLAIN, the defaults sorted in parallel (2 workers), while with `work_mem` 256MB the planner chose a serial sort (both spilled to disk).
  The index schema, with `random_page_cost` 1.1, chose a full walk of the repo_id B-tree and took 214 s cold (heap 36 s).

## Decision 1: Record the reproducibility results, supplement the rules, and re-check in the first phase 6 measurement
- The 2026-12-05 verdict (38/44) stays. Failed cells are not re-measured to cover them up, and the thresholds (ADR-028 Decision 2) are not widened after seeing results.
- **Cold repetitions go from 3 to 5** (every engine, `cold_repeats` in `bench/config/*.toml`). Warm stays at 5 (excluding 1 warm-up).
  The failures came from a median of 3 cold runs being dragged by a single spike. With 5, the median holds even with two spikes.
- **The first phase 6 EC2 measurement runs two rounds.** On the same day `bench/check_repro.py` re-judges under the new rule (5 cold runs).
  No separate EC2 session, so no extra setup time or cost.
  Cells that fail again are not covered up; they are marked "unstable" in the result tables, and no conclusion is drawn from them.
- Phase 4 is closed as harness complete. Final satisfaction of the reproducibility criterion is checked in the first phase 6 measurement.

## Decision 2: Differences smaller than measurement error are not used as conclusions
In phases 5 and 6, when comparing the medians of two settings (layout, engine, PG settings),
if the difference is within that engine's reproducibility threshold (local 5% or 0.05 s, Athena 15% or 0.5 s), it is written as "no difference (within measurement error)".
In particular, it was confirmed that 20–30% differences between short queries of 3 s or less can't be distinguished with this measurement method.

## Decision 3: PG keeps the ADR-028 settings as the main result and also measures the defaults
- The main phase 6 PG results use the ADR-028 settings as they are. ADR-028 decided "don't re-pick settings after seeing results",
  and switching to faster settings after seeing results would break that principle.
- Instead, phase 6 **also measures PG heap and index × Q1–Q3 × M with the defaults** (`postgres_engine.py --settings-id default`, `bench/ec2/pg_settings.py reset`).
  Those results are reported separately from the engine comparison table as "cases where settings changed the execution plan", with an EXPLAIN kept for each query.
- Among ADR-028 Decision 1's reasons, "with defaults, spilling to temporary files means measuring insufficient settings rather than storage structure" did not hold for Q1 (both settings spilled).
  This is noted in ADR-028 as a supplement. The setting values themselves don't change.

## Decision 4: The cause of DuckDB cold runs splitting into two clusters is not investigated now
- Report 5 cold runs together with min–max.
- If phase 6 conclusions are affected by this variation (if a comparison hits the Decision 2 criterion), investigate then by recording disk statistics as well.

## What we accept
- The phase 4 completion criterion ("median deviation within the threshold across two runs") isn't fully met within phase 4 and carries over to the first phase 6 measurement.
- 5 cold runs lengthen measurement time. PG index Q1 cold (about 3.5 minutes) is the largest, adding about 7 minutes per index layout run.
- Measuring PG defaults adds about 30–40 minutes of EC2 time in phase 6.
