# ADR-005: Benchmark query source = 4 existing marts + mechanism queries

[한국어](005-benchmark-query-source.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16). Individual query SQL is fixed separately.

## Decision
- **4 real workload queries**: the core logic of the existing dbt marts becomes benchmark queries.
  - trending_repos: daily aggregate per repo → 7-day moving sum → Top 100 (window, high-cardinality group-by)
  - contributor_retention: cohort by first active month → monthly retention (COUNT DISTINCT, window, wide date scan)
  - language_trends: daily aggregate per category → compare with 7 days earlier (simple aggregate, reads only some columns)
  - label_usage: expand the PR label array → Top 20 (semi-structured processing, bronze vs silver)
- **3–4 mechanism queries**:
  - One specific day (partition pruning)
  - One specific repository (sorting, min/max statistics)
  - `SELECT *` vs only the needed columns (columnar storage)
- 7–8 in total.

## Options considered
| Option | Why rejected |
|---|---|
| Existing marts only | No query shows mechanisms like partition pruning or single-repo lookup |
| Mechanism queries only | Clean root-cause analysis, but "queries nobody actually runs" are less convincing |

## Rationale
- Explaining "why the real dashboard query was slow" is the strongest story.
- Mechanism queries act as controls that isolate and prove the cause of differences seen in the real queries.
