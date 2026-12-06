# ADR-014: Benchmark query set v1 = 7 queries

[한국어](014-query-set-v1.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16). SQL is written and frozen in phase 4.
- **2026-11-22: Q4 definition changed per ADR-016** (daily Top 20 labels by "number of PRs with the label").
- **2026-11-28: Q1, Q2, Q3 changed per ADR-021** (Q1 rank = 7-day moving sum of distinct contributors, Q2 = cohort by first active day, Q3 = compare with the previous day. For Q2 and Q3 only the benchmark queries change; the gold marts stay). The result column rule (integer columns only, no ORDER BY) is also in ADR-021.
- **2026-11-29: v1 frozen.** Content hashes of the per-engine SQL (DuckDB, Athena, PostgreSQL, 8 files each = Q1–Q6 + Q7a, Q7b, ADR-029) and the 4 Snowflake baseline SQL files are stored in `bench/queries/v1/FROZEN.json` and checked by `tests/test_queries_frozen.py`. Checked before freezing: result hashes match across the three engines (including PG heap and index) at XS and S, and Athena Q1–Q4 result hashes at M match the Snowflake baseline (2026-11-28).
- Makes ADR-005 (query source) concrete.

## Decision
| # | Query | Source | Mainly used for |
|---|---|---|---|
| Q1 | trending_repos: daily aggregate per repo → 7-day moving sum → Top 100 (rank = distinct contributors, ADR-021) | mart_trending_repos | Engine comparison, E2 |
| Q2 | contributor_retention: cohort by first active day → retention 0–6 days later (the mart uses monthly cohorts, ADR-021) | mart_contributor_retention | Engine comparison, E2 |
| Q3 | language_trends: daily category aggregate → compare with the previous day (the mart compares with 7 days earlier, ADR-021) | mart_language_trends | Engine comparison, E2 |
| Q4 | label_usage: daily Top 20 PR labels by `count(distinct repo_id, pr_number)` (ADR-016) | mart_label_usage (updated to the new definition in phase 3) | Engine comparison, E5 (bronze vs silver) |
| Q5 | One specific day | Mechanism | E1 (partition pruning) |
| Q6 | One specific repository | Mechanism | E3 (sorting, min/max statistics) |
| Q7 | `SELECT *` vs only the needed columns | Mechanism | E4 (columnar storage) |

## Rationale
- Each experiment (E1–E5) has at least one query that proves its effect.
- Mechanism queries went from 4 to 3. Once the experiment scope was set, the 4th candidate had no experiment to serve.

## Rules
- Mart queries carry over the dbt model logic but run as a single SQL statement in the benchmark (not through dbt).
- Engine-specific syntax differences live in `bench/queries/v1/<engine>/`, and consistency checks prove the results are the same.
- To change them after freezing, create v2 and write a new ADR.
