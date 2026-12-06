# ADR-009: Four data scales, fixed period = October 2026

[한국어](009-data-scale-and-period.md) · English (translation; the Korean version is the source)

- Status: **Partly superseded (2026-11-22).** The fixed period changed to **July 2026** per ADR-016. The four scales and the measurement rules remain valid.
- Questions resolved: Q3-2, Q3-3

## Decision
| Scale | Period | Use |
|---|---|---|
| XS | 1 hour | CI, dbt tests |
| S | 1 day | Development, small-file experiment |
| M | 7 days | Main benchmark |
| L | 30 days | Scale comparison, retention (monthly cohort) query |

- ~~Fixed period: October 2026 (UTC).~~ → ADR-016: **July 2026 (UTC).** Exact ranges: XS = 07-22 14:00, S = 07-22, M = 07-20 to 26, L = 07-01 to 30.
- Each benchmark result records the Iceberg snapshot ID to prove it is the same data.
- **All 3 engines are measured at all 4 scales** (including PostgreSQL).

## Rationale
- "The last N days" changes the data on every run and can't be reproduced. A past period is fixed instead.
- L is needed for the monthly cohort query to mean anything, and to see how each engine grows with scale (linear or not).

## Risks and rules
- Loading L (30 days) into PostgreSQL may take a lot of time and disk (possibly hundreds of millions of rows).
  - Load time and disk usage are recorded as results themselves.
  - If the laptop disk runs out or loading takes unrealistically long, stop and record that as a result (the threshold is set in phase 1 after seeing the real size).
- If raw files for the fixed period are missing from S3, fill them with `backfill.py`.
