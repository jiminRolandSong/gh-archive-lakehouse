# ADR-006: silver schema, PR label table, partition key

[한국어](006-silver-schema-and-partition.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16)
- Makes ADR-004 (layers) and ADR-005 (query source) concrete.

## 1. PR labels = a dedicated silver table
- One label = one row. The existing `int_pr_labels` logic is stored as a table.
- Rejected: a list-type column (every query needs UNNEST with engine-specific syntax, and values inside lists have weak statistics) / handling only from bronze JSON (no bronze vs silver comparison possible)
- To check in phase 1: whether labels live at `payload.labels` or `payload.pull_request.labels`, using real data

## 2. silver schema (only the columns queries use)
**silver_events**: event_id(string), event_type(string), created_at(timestamp), actor_id(bigint), actor_login(string), repo_id(bigint), repo_name(string)
- No columns are taken from payload, because the query set doesn't use payload.
- As a result, the bronze vs silver comparison (E5) is done only with the label query.

**silver_pr_labels**: event_id, created_at, repo_id, repo_name, actor_id, pr_number(int), label_name(string), label_color(string)

**event_id = string**: keeps the original format. There are no range lookups by id, and filtering files during a merge is handled by the `created_at` condition. No conversion failures to handle either.

## 3. Partition key
- **silver_events: `day(created_at)`**
  - Rationale: all 4 queries are date based. An hourly incremental merge (re-reading the last 3 hours) touches only the last 1–2 days' partitions.
  - Rejected: none (date filters would rely only on statistics) / hour (small files) / month (a one-day lookup looks at a whole month) / day + event type (PushEvent skew creates small files)
  - Hourly partitions are built only as a variant table for the small-file experiment (E2).
- **silver_pr_labels**: monthly or no partitions. Decided after measuring the real size.
  - **Decision (2026-11-28, ADR-022): `day(created_at)`.** The deciding factor is the incremental method (replacing a date range), not size. Without partitions, the daily DELETE would leave delete files.
