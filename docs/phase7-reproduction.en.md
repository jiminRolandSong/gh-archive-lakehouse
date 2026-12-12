# Phase 7 clean-EC2 reproduction (2026-12-06)

[한국어](phase7-reproduction.md) · English (translation; the Korean version is the source)

## Summary
- **Reproduction succeeded.** On a new EC2, following only the README and `bench/ec2/README.en.md`, I ran setup and one measurement round. All 16 (scale, query) pairs gave **the same answers** (row counts and result hashes) as the previous session. 0 invalid.
- **The conclusions hold.** DuckDB was fastest in all 32 engine cells, and the cells where the gap to Athena was under 1.3× were the same M Q1 and Q3 as before. E1 (about 10× Athena scan on M), E2 (hourly files faster on S, about the same on M) and E5 (bronze 43–274× slower) have the same direction and similar sizes.
- **"The first round on a new EC2 is slower" happened again.** Comparing this round 1 with the previous session's round 1, only 19 of 100 cells failed (2 of 52 for DuckDB). Against the previous session's round 2, 47 failed. First rounds match each other; second rounds are 6–10% faster.
- Two documentation problems were found and fixed (below).

## What was run
| Item | Content |
|---|---|
| Code | main `b2f5dd5` (right after #57 was merged) |
| EC2 | m7i.xlarge, gp3 50 GB, us-east-1. Created with Terraform and deleted afterwards |
| Scope | `setup.sh` + `run_round.sh r1` once. PG defaults, evidence collection and the S3 comparison (each measured only once last time) were left out |
| Time and cost | Round 1 about 73 minutes (11:32–12:45 UTC). Cost expected under $1 (about 2 hours of EC2 + Athena) |
| Results | `bench/results/clean_ec2_20261206/` (14 measurement files, consistency, 2 reproducibility checks, logs) |

Why a subfolder: the report reads only files directly under `bench/results/`. The official tables (round 2 of the 2026-12-06 session, `--until 20261206T061858Z`) stay as they are, and this reproduction is compared separately.

## Consistency
`consistency_20261206T124531Z.jsonl`: 0 invalid among 16 (scale, query) pairs. It was checked together with the previous session's result files, so the answers are **the same across sessions**.

## Reproducibility: which round to compare with
With the same thresholds (local 5%, Athena 15%, ADR-028), this round 1 was compared with each of the previous session's two rounds.

| Comparison | Failed | DuckDB | Athena | PG | Check file |
|---|---|---|---|---|---|
| Previous round 1 → previous round 2 (reference, existing) | 48/100 | 30/52, median ratio 0.903 | 11/36, 1.000 | 7/12, 0.943 | `repro_20261206T050418Z.jsonl` |
| Previous round 2 → this round 1 | 47/100 | 25/52, 1.082 | 13/36, 1.004 | 9/12, 1.086 | `repro_vs_prev_r2_20261206T124628Z.jsonl` |
| **Previous round 1 → this round 1** | **19/100** | **2/52, 0.978** | 10/36, 1.013 | 7/12, 1.016 | `repro_vs_prev_r1_20261206T125335Z.jsonl` |

Median ratio = median over cells of (later round / earlier round).

Interpretation:
- **On a new EC2, the first round is 6–10% slower than the second for DuckDB and PG, and this reproduces across sessions.** Between first rounds, 50 of 52 DuckDB cells matched within 5%.
- So the previous session's 48/100 failures are closer to "a steady slowdown mixed into round 1" than to "noisy measurements". The cause is still unknown (`%steal` 0; see the previous session's investigation).
- Athena fails 10–13 cells in every comparison with no direction. It is serverless and varies regardless of round.
- PG fails 7–9 cells whichever round it is compared with; index cells in particular differ by 10–16%. PG cells vary a lot to begin with.
- This result can support the second-round procedure (declaring the first round a warm-up in advance). That is decided separately before the second round starts.

## Whether the conclusions hold
| Conclusion | Official tables (previous round 2) | This round 1 |
|---|---|---|
| Fastest in engine comparison | DuckDB in all 32 cells | DuckDB in all 32 cells |
| Gap to Athena under 1.3× | M Q1, Q3 | M Q1 cold 1.15×, Q3 cold 1.11×, Q3 warm 1.28× |
| E1 Athena M scan (nopart/day, Q5) | about 10× | 9.9× |
| E2 Q2 S cold (daily file → hourly files) | 0.44 s → 0.26 s | 0.48 s → 0.28 s |
| E2 Q2 M cold | about the same | 1.36 s → 1.36 s |
| E5 Q4 bronze/silver | 45–280× | 43–274× |

## Documentation problems found and fixed
1. The last hint from `setup.sh` said to run `bash bench/ec2/run_round.sh r1` directly. The README says to detach it with `setsid nohup`, because the measurement stops if the SSM session drops. → The hint now matches the README.
2. In step 8 of `bench/ec2/README`, the explanation of `<LAKE_BUCKET>` came **after** the commands, so the placeholder was typed as is ("No such file or directory"). `terraform output` isn't available inside the EC2. → Added a step before the commands: look up the name on the laptop and set it on the EC2 with `export LAKE_BUCKET=...`.

## Resource cleanup
- The benchmark EC2 is terminated and no disk is left (checked 2026-12-06 12:52 UTC). The only EC2 left is the daily job's NAT instance (t4g.nano) and its 8 GB disk.
- The account has one 8 GB snapshot (for an AMI) created on 2026-01-28. It wasn't made by this project's Terraform, so it was left alone.
- Billing check (Cost Explorer, 2026-12-12): the reproduction cost about $0.3. EC2 m7i.xlarge for about 1.5 hours (11:20–12:52 UTC) × $0.2016 ≈ $0.31; Athena, computed from the scanned bytes in the result files, was under $0.01. The $2.48 billed for 12-06 also includes the official session (r2, r3) that ended early that morning, so the daily bill alone can't separate them.
- The only charges left after the reproduction are the daily job's: 12-07–10 were steady at about $0.36 a day (whole account; this project's share is $0.32), and no more m7i instance or disk charges appear (EC2 has only the NAT t4g.nano and one 8 GB disk).

## Related rules and decisions
- CLAUDE.md §5 rules 2 (results are append-only), 5 (rounds and check), 8 (numbers generated by the report), §6 (EC2 only while measuring)
- [ADR-017](adr/017-benchmark-environment-ec2.en.md) (official measurements on EC2), [ADR-028](adr/028-phase4-pg-settings-and-reproducibility.en.md) (reproducibility thresholds), [ADR-030](adr/030-reproducibility-and-pg-settings-revisited.en.md), [ADR-032](adr/032-direction-only-conclusions.en.md)
