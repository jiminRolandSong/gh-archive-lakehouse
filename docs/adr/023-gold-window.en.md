# ADR-023: gold marts = latest 90 days, rules for porting the v1 marts to Athena

[한국어](023-gold-window.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-28)
- Related: ADR-004 (layers), ADR-016 (Q4 and label_usage definition), ADR-021 (Q1 ranking), ADR-022 (incremental)
- Implementation: phase 3 PR 4 (`models/intermediate/`, `models/marts/`)

## Background
- The lake holds only all of July 2026 (the benchmark's fixed period) and data from 2026-11-28 on. August–November were not filled because the source was unstable (issue #326).
- The v1 marts use a "7-row" moving sum (`rows between 6 preceding`) and `lag(event_count, 7)`. Computed over the whole period, the row after July 31 would be November 28, and the first week of November would mix in July values.

## Decision 1: gold computes only the 90 days ending at the latest data date
- `int_gold_window` returns the start time as the max `created_at` date in silver_events minus `gold_window_days - 1` days (default 90, `dbt_project.yml` vars).
- The marts don't read silver directly; they go through `int_gold_events` and `int_pr_labels` (silver within the window).
- The reference is the **data date**, not the run date. If there is only July data, it computes July; once November data arrives, July drops out naturally.
- gold is rebuilt fully every day (`table`). Reads are bounded to 90 days, so the daily scan doesn't grow.

### Options considered
| Option | Why rejected |
|---|---|
| Compute the whole period with calendar-based windows | Moving sums would have to be rewritten with self-joins etc., moving away from the v1 logic, and the scan would keep growing from reading all of silver daily |
| v1 as is (row-based, whole period) | The first week of November's moving sums and 7-days-earlier comparisons would mix with July values |

### Costs
- July disappears from the dashboard (the benchmark uses silver directly, so it's unaffected).
- The cohort in `mart_contributor_retention` is "the month first seen within the gold window". v1 was "the month first seen within the loaded data", so the nature is the same.
- If days are missing within the 90 days, the row-based window skips them, as in v1.

## Decision 2: Rules for porting the v1 marts to Athena (Trino)
- The logic stays as in v1; only the syntax changes. Changes:
  - `datediff('month', a, b)` → `date_diff('month', a, b)`
  - `date_trunc('day', created_at)` → `cast(created_at as date)` (date columns as the date type)
  - No `qualify` → a ranking subquery + `where`
  - `lateral flatten` → not needed (silver_pr_labels is already expanded)
  - Integer division: Trino keeps only the quotient when dividing integers. `safe_divide` casts the numerator to double (so retention_rate, wow_growth_rate and code_contribution_ratio are decimals as in v1)
  - No multi-column `count(distinct a, b)` → count a string concatenating the two values (`mart_label_usage`)
  - Remove `order by` at the end of marts (meaningless when stored as a table; the reader sorts)
- Definition changes follow the earlier ADRs:
  - `mart_trending_repos`: rank = `rolling_7d_contributors` (ADR-021). Column added.
  - `mart_label_usage`: rank and value = number of PRs with the label, `labeled_pr_count` (ADR-016). v1's `label_applied_count` and `unique_prs` removed.
- `stg_gh_events` (v1 staging) was deleted. Parsing and deduplication happen in silver.
- intermediate models are ephemeral as in v1, so dbt tests can't be attached. v1's surrogate key column and its uniqueness test are removed, and the marts get column-combination uniqueness tests (`dbt_utils.unique_combination_of_columns`).

## Impact
- Streamlit (phase 3 step 6) must follow the renamed columns: the trending ranking basis and the label screen (`label_applied_count` → `labeled_pr_count`). The meaning of the metrics changed; this is not a new feature (ADR-016, 021).
- The insights (`insights/`) read the same columns, so they are fixed together in step 5.
