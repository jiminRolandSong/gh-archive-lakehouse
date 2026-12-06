# ADR-012: Laptop engine cost = shown as converted cloud cost

[한국어](012-local-engine-cost.md) · English (translation; the Korean version is the source)

- Status: **Partly superseded (2026-11-22).** Per ADR-017, official measurements run on EC2 m7i.xlarge, so cost is not a "conversion" but **the actual instance's price × run time**. The formula and the "never show $0" principle remain valid.
- Questions resolved: Q3-7

## Decision
- Per-query cost for DuckDB and PostgreSQL is ~~converted to the cost of renting a similar EC2~~ **calculated from the price of the EC2 used for measurement (m7i.xlarge, us-east-1 On-Demand)**.
  - Formula: `run time (s) × instance hourly price / 3600`
- The instance (type, region, hourly price, date checked) is stated in `bench/config/` and the README. (Checked 2026-11-22: $0.2016/hour)
- Athena uses its real billing formula: `bytes scanned → TB × $5`, 10 MB minimum per query.
- The benchmark scripts calculate this automatically and store the raw numbers (run time, bytes scanned) alongside the cost in the result files.

## Options considered
| Option | Why rejected |
|---|---|
| $0 + footnote | Can't answer the objection "then why not just use local engines for everything?" |
| Both $0 and converted cost | Makes the table complicated. Raw numbers are stored, so it can be recalculated later if needed |

## Rationale
- Engines can be compared on the same basis (hourly compute cost).
- It leads to real operating decisions, such as "local engines are cheap for small data, but keeping a server on all the time adds that cost".

## Limitation (stated in the README)
- Cost reflects only the time spent running queries. The idle cost of keeping a server on is explained separately.
