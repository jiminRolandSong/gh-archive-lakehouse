# ADR-004: Table layers = bronze + silver (+ existing marts as gold)

[한국어](004-schema-bronze-silver.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16)
- Questions resolved: Q2-1, Q2-2, Q2-3

## Decision
- Flow: `S3 raw JSON → bronze → silver → gold (existing dbt marts)`
- **bronze**: common columns (event_id, event_type, created_at, actor, repo) + `payload` kept as a JSON string. Preserves the original.
- **silver**: common columns + frequently used payload fields extracted as typed columns. **No raw JSON column.**
- The payload fields extracted into silver are **only those the benchmark queries actually use** (derived from the ADR-005 query set).
- Benchmarks target silver by default. bronze is used only in the "JSON vs typed columns" experiment (E5).

## Options considered
| Option | Why rejected |
|---|---|
| One wide table (payload JSON) | Every payload analysis parses JSON. Queries would do silver's job every time |
| One table per event type | Close to 15 tables, more dbt models and benchmark targets. Not manageable at 5–8 hours a week |

## Rationale
- Answering the same question from bronze (JSON parsing) and silver (typed columns) proves the cost of semi-structured storage on the same data.
- Because bronze preserves the original, changing silver fields doesn't require downloading GH Archive again.

## Costs
- Storage roughly doubles (1–2 dollars a month at tens of GB).
- A full Athena scan of bronze JSON multiplies the cost. Experiments on bronze run on a DuckDB local copy by default.
