# ADR-016: Fixed period changed to July 2026, Q4 definition changed to "PRs per label"

[한국어](016-period-july-and-q4-definition.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-22)
- Supersedes: ADR-009's fixed period (October 2026), ADR-014's Q4 definition
- Evidence: `docs/spike/phase1-results.md` §0, §2-1, §2-2
- History: on the same day August was chosen first, but measurements showed August was unstable after the 17th, so it was corrected to July. Nothing was built on the August decision.

## Decision 1: Fixed period = July 2026 (UTC)

| Scale | Range | Notes |
|---|---|---|
| XS | 2026-07-22 14:00 | |
| S | 2026-07-22 | 498.7 MB for the day (gz) |
| M | 2026-07-20 to 07-26 (7 days) | about 3.5 GB total (gz). Avoids 07-16 |
| L | 2026-07-01 to 07-30 (30 days) | The two hours 07-16 22:00 and 23:00 are small. Noted in the results documents |

- The definitions of XS/S/M/L (1 hour / 1 day / 7 days / 30 days) and the rule "all 3 engines at all 4 scales" stay as in ADR-009.

### Rationale (measured hourly gz sizes, `ingestion/check_hour_sizes.py`)
- **July:** all 744 files exist. Days are even at 481–571 MB, hourly median 21.0 MB. Only two hours are below half the month's median: 07-16 22:00 and 23:00.
- **August:** all 744 exist but unstable from the 17th. The 18th–21st drop sharply (the 20th is 91.5 MB), and the 25th–31st drop again. The longest unbroken range is 08-08 to 16 (9 days), so L (30 days) can't be built.
- **September–October:** gharchive.org issue #326 (unresolved). PushEvent drops sharply in September, plunges on 10-15, and from 10-27 is about 3 thousand per hour (normal is 50–160 thousand).
- S, M and L all fit within one month, which keeps Q2 (monthly cohort) and the explanation of results simple.

### Remaining risks
- In a June sample PushEvent is 84%. The skew in event types is accepted as a property of the data and recorded in the size table.
- Estimated silver size: L about 3 GB, M about 0.7 GB (silver about 20% of gz, ratio from the June sample). The §5 "too small" judgment is made after the real silver is built.

## Decision 2: Q4 = daily Top 20 PR labels by "number of PRs with the label"

- `silver_pr_labels` still expands `payload.labels` into one row per label (ADR-006 unchanged).
- Q4 and `mart_label_usage` rank labels by `count(distinct repo_id, pr_number)`.
- Meaning: "the number of PRs that had the label at the time of a label event that day". Removed labels aren't reflected.

### Rationale
- Since the 2025-10-07 GitHub Events API change, `payload.pull_request` keeps only id, url, number, head and base. Labels are in `payload.label` (the label just added) and `payload.labels` (all current labels on the PR) (confirmed with a June sample).
- Two problems in the existing mart:
  - `label_applied_count = count(*)`: every labeled event expands all labels, so labels added earlier are counted many times. Ranking also uses this value.
  - `unique_prs = count(distinct event_id)`: event_id is the ID of the label event, not of the PR.
- Alternatives considered:
  - Keep the existing definition: the numbers mean the wrong thing.
  - Use `payload.label` (number of times added): correct meaning, but array expansion disappears and half of E5 ("JSON parsing and array expansion are expensive") is lost.
- The chosen option has the right meaning and leaves E5 and ADR-006 untouched.

### Impact
- Q4 of the Snowflake baseline (Q1–Q4) is also written with the new definition. The baseline is "the same query run on the previous architecture", so it doesn't need to match the old mart numbers.
- In phase 3 `mart_label_usage` is changed to the new definition. The numbers on the Streamlit label screen change; this is a bug fix, not a new feature. Noted in the PR description.
- v1 SQL isn't frozen yet (phase 4), so no v2 is needed.
