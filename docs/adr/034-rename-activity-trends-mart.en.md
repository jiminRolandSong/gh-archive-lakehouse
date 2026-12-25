# ADR-034: Rename the gold mart mart_language_trends to mart_activity_trends

[한국어](034-rename-activity-trends-mart.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-12-25)
- Related: ADR-005, 014, 021 (Q3 and the mart), ADR-023 (gold marts), ADR-026 (exports for Streamlit)

## Background
This mart holds daily totals per event category (code, star, issue, etc.) and a comparison with 7 days earlier. It has no programming language data, so the name is misleading.

## Decision
- Rename the mart to `mart_activity_trends`. The calculation and columns stay the same.
- The export file has been `exports/gold/activity_trends.json` from the start, so it doesn't change. Streamlit reads only this file, so it keeps working whatever the deployment order.
- The benchmark query ID `q3_language_trends` doesn't change. The SQL files are frozen by `FROZEN.json` and past result rows use this name. Documents describe Q3 as "activity trends (by event category)".
- Earlier ADRs are not edited. `mart_language_trends` in them is the old name of this mart.

## Consequences
- On deployment, dbt creates a new table. dbt does not drop the old Glue table `gh_archive_gold.mart_language_trends`; it stays there and is no longer updated.
- A person decides whether to drop the old table after seeing the daily job succeed with the new mart.
