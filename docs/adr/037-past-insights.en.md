# ADR-037: Let the dashboard show insights from past dates

[한국어](037-past-insights.md) · English (translation; the Korean version is the source)

- Status: Proposed (2026-12-30, accepted when this PR is merged)
- Supplements: ADR-026 (Streamlit reads only S3 `exports/`). Makes a second exception to "no new Streamlit features" in CLAUDE.md §7 (the first is ADR-035)
- Related: ADR-025 (daily insights)

## Background
The daily job also saves each insight as a per-date file. The dashboard reads only `latest.json`, so there is no way to see past briefings.

## Decision
1. **Add one date picker to the `Daily Insights` tab.** It opens on the latest briefing. Picking another date reads `exports/insights/date=YYYY-MM-DD/insight.json`. No new text is generated.
2. **Dates start at 2026-12-05.** Files exist from 11-28, but the 6 from 11-29 to 12-04 were cut off at the output length limit (1,024 tokens). Every briefing from 12-05 on is complete (32 files checked on 2026-12-30).
3. **If a date has no file, show a note instead of an error.** The app's key can't list files, so S3 returns `AccessDenied` even for a missing file. The picker appears only after `latest.json` has been read, so an `AccessDenied` at that point is taken to mean the file is missing. Other errors are still shown as errors.
4. This date picker is the only addition. Other new Streamlit features stay out of scope.

| Option | Why rejected |
|---|---|
| Give the app list permission and show only dates that exist | Widens the IAM permission and needs an apply. Days without a briefing are rare |
| The daily job writes a file listing the dates | The daily job would have to change and be redeployed |
| Show the 6 cut-off briefings too | They end mid-sentence, so readers may take them for a bug. Regenerating them costs money |

## Consequences
- AWS permissions, costs and the daily job don't change. The 11-28 to 12-04 files also stay in S3.
- Per-date files are never deleted, so one more date becomes available each day.
