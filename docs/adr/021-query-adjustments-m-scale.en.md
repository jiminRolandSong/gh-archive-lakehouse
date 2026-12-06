# ADR-021: Benchmark query adjustments (Q1 ranking, Q2 daily cohort, Q3 previous-day comparison), integer result columns only

[한국어](021-query-adjustments-m-scale.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-28)
- ADR changed: ADR-014 (Q1, Q2, Q3 definitions)
- Evidence: `docs/spike/phase1-results.md` §2-3 "finding 2", §2-3b

## Decision 1: Q1 (trending_repos) rank = 7-day moving sum of distinct contributors

- The daily aggregate per repository stays (stars, forks, code events, distinct contributors).
- The ranking column changes from `rolling_7d_stars` to `rolling_7d_contributors` (= 7-row moving sum of daily `count(distinct actor_id)`).
- Meaning: "the sum, over the last 7 days, of the number of active people counted per day (person-days)". Not the number of unique people over the whole 7 days. `count(distinct)` over a 7-day window would change the query structure and make it heavier, so daily values are summed as in v1.
- Stars (`rolling_7d_stars`) and the other moving sums remain as result columns.
- In phase 3 `mart_trending_repos` changes to the same basis. The Streamlit ranking screen changes; this is a metric fix to match the data, not a new feature. Noted in the PR description.

### Rationale
- In July 2026, PushEvent is 93.7% and WatchEvent (stars) is about 1,300 a day. A Top 100 by stars has many ties (spike M: 1,497 rows for 7 days, about 214 rows a day on average), so it means little as a ranking.
- Query cost stays the same. The cost comes from aggregating all events by repository and date, and distinct contributors was already computed in v1.
- Alternatives considered:
  - Keep stars: nothing to change, but the tie problem remains.
  - Total events: because of the PushEvent skew, repositories with frequent bot pushes rise to the top. Distinct contributors counts one bot as 1 person.

## Decision 2: Q2 = cohort by first active "day", Q3 = previous-day comparison (benchmark queries only)

- **Q2 (contributor_retention):** the cohort changes from first active month to **first active day**. Result: cohort day × number retained 0–6 days later (up to 28 rows at M).
- **Q3 (language_trends):** the comparison changes from 7 days earlier (`lag(event_count, 7)`) to **the previous day** (`lag(event_count, 1)`). Result column name: `event_count_prev_day`.
- **The gold marts (`mart_contributor_retention`, `mart_language_trends`) stay as they are** (monthly cohort, 7-days-earlier comparison). Only the benchmark queries change. Of ADR-014's rule "carry over the mart logic", only Q2 and Q3 differ in time unit.

### Rationale
- The M scale is one week (07-20 to 26). With the original definitions the results don't work.
  - Monthly cohort: all 7 days are in July, so there is one cohort and one result row (`months_since_first` is always 0).
  - 7-days-earlier comparison: within 7 days, every 7-days-earlier value is null.
  - With empty results, the cross-engine consistency check (result hash) verifies almost nothing.
- The load stays the same. The cost comes from aggregating all events by developer and date or by category and date; the window functions afterwards (min, first_value, lag) and small aggregates have the same shape. Only the units change (month → day, 7 → 1).
- Why the marts stay: the dashboard shows the whole accumulating period, where monthly cohorts and 7-days-earlier comparisons are meaningful. There's no reason to carry the benchmark's constraint (a fixed week) into the dashboard.
- Alternative considered: extend M to a month or more. That would change ADR-016's scale definitions (M = 7 days) and the size table already measured, and Snowflake loading would have to be redone.

## Decision 3: Benchmark query results contain only integer (and date and string) columns

- The marts' ratio columns (`retention_rate`, `wow_growth_rate`) are removed from the queries. The numerator and denominator columns are in the results, so they can be recomputed.
- Picking `repo_name` with `max_by` (Q1) is removed. With ties at the same timestamp, engines can return different values. PostgreSQL also has no `max_by`.
- Date columns are cast to the date type (the result type of `date_trunc` differs by engine).
- No ORDER BY in the results. Row counts + sorted hashes are computed by the harness (CLAUDE.md §5-7).

### Rationale
- The cross-engine consistency check (CLAUDE.md §5-7) compares result hashes. Floating-point division differs by engine in digits and types (decimal / double), so even the same answer gets a different hash.
- The removed calculations are divisions on small, already-aggregated results, so they barely affect the workload.

## Impact
- The Snowflake baseline Q1–Q4 (`bench/queries/v1/snowflake/`) is written to this standard first. The baseline is measured only once, so in phase 4 the v1 SQL for the other engines must follow **the same logic and the same result columns**. Changing the logic would make comparison with the Snowflake baseline impossible.
- Freezing is still phase 4. Changing Q1–Q4 logic before then would require re-measuring the Snowflake baseline, so in practice it won't change.
- Not compared with the numbers of the spike's temporary Q2 and Q3 (`bench/spike/sql/m_check/`), whose definitions differ.
