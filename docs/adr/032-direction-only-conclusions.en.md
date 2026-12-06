# ADR-032: A "direction confirmed" rule for unstable cells; reproducibility thresholds unchanged

[한국어](032-direction-only-conclusions.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-12-06)
- Supplements: ADR-030 (Decision 1 "no conclusions from unstable cells", Decision 2 judgment), ADR-028 Decision 2 (reproducibility thresholds)
- Evidence: `docs/phase5-layout-results.md` "Reproducibility", `bench/results/repro_20261206T050418Z.jsonl`,
  `bench/results/diagnostic_repro_r2_r3_20261206.txt`, `diagnostic_repro_r1_r3_20261206.txt`, `bench/results/ec2_session_20261206/r1–r3.txt`

## Background
In the 2026-12-06 EC2 session, phases 5 and 6 were measured in two rounds (ADR-030 Decision 1). The round 1 vs round 2 reproducibility check failed 48 of 100 cells.
- For DuckDB and PG, all of round 1 was about 6–11% slower (median per-cell ratio DuckDB 1.107, PG 1.061). Athena varied with no direction.
- `%steal` was 0, and cold I/O cells passed. The cause couldn't be confirmed from inside the VM.
- Diagnostic round 3 (decided before running that it wouldn't be used for the check or tables): rounds 2 vs 3 failed 17 cells, rounds 1 vs 3 failed 45. Even between rounds 2 and 3, PG index differed by 10–13%.

Following ADR-030 and drawing no conclusions from unstable cells would also throw away cells whose differences are tens of times the round-to-round variation
(e.g. E5 warm bronze/silver 74–86× and 276–285×, E4 DuckDB Q7b/Q7a about 0.09×). Discarding cells where the variation can't possibly flip the conclusion goes beyond the rule's purpose (not using measurement error as conclusions).

**This rule was made after seeing the results.** So its scope is narrowed to "which side is faster", and sizes are not concluded.

## Decision 1: Even an unstable cell is written as "direction confirmed" if it differs greatly in the same direction in every round
- Condition: in **every round** of the session (including the diagnostic round), the ratio is **at least 1.3×** or **at most 1/1.3×** in the same direction.
  - Phase 5: ratio = variant median / baseline median
  - Phase 6 main engine comparison: ratio = second-fastest run / fastest run. The fastest run must be the same in every round.
- 1.3× (30%) is more than twice the largest round-to-round variation observed in this session (about 13%).
- Allowed conclusions: "the variant is faster/slower", "the fastest engine is X". **Not allowed: a size like "N times".** Sizes are written only as per-round ratio ranges (e.g. "74–86×, varies by round").
- Round 3 is still not used for the check (reproducibility) or the tables (round 2 values). It is used only for direction confirmation. More rounds make the condition stricter, so it doesn't loosen conclusions.
- Implementation: `bench/report/direction.py`, report option `--rounds <round list files>`. The mark column in the tables shows "direction confirmed (per-round ratio range)".

## Decision 2: The reproducibility thresholds (local 5%, Athena 15%) and the 48/100 verdict don't change
- Widening the thresholds after seeing results would move the standard to turn failures into passes. Same reason as ADR-030 Decision 1.
- "Round-to-round variation in this environment was 5–13%" is recorded as a limitation in the results documents.
- To change the thresholds, decide in a new ADR **before the next measurements start (second round: E3, L)**.

## Decision 3: No more rounds are run for judgment
- The cause of round 1 being slow is unknown, so more rounds could run into the same thing. The gain is uncertain for the EC2 cost and time.

## Results
- 2026-12-06 report: 12 of the phase 5 unstable cells are direction confirmed (E1 DuckDB M cold, E2 S Q1 and Q3, E4 DuckDB and Athena M warm, E5 warm).
  In phase 6, "fastest = DuckDB" is direction confirmed in 28 of 32 cells. M Q1 and Q3 (cold and warm) aren't confirmed because the gap to Athena was below 1.3× in at least one round.
- Report command: `make report ARGS="--until 20261206T061858Z --rounds bench/results/ec2_session_20261206/r1.txt bench/results/ec2_session_20261206/r2.txt bench/results/ec2_session_20261206/r3.txt"`
