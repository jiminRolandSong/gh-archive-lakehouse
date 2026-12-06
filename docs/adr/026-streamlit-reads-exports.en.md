# ADR-026: Streamlit reads only the JSON the daily job exports to S3 (option B)

[한국어](026-streamlit-reads-exports.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-29)
- Related: ADR-019 (Streamlit changes only its data source), ADR-024 (daily job), ADR-025 (insights JSON)
- Implementation: phase 3 PR 8 (`streamlit_app.py`, `orchestration/mwaa/pipeline.py`, `infra/terraform/main/streamlit.tf`)

## Background
v1 Streamlit queried Snowflake marts. Phase 3 removes Snowflake, so it has to read gold (Athena, Iceberg) instead.
The app runs on Streamlit Community Cloud, which can't assume an AWS role (no OIDC), so any approach needs a long-lived key.

## Decision 1: A fourth daily task, `export_gold`, exports gold to JSON
- Runs after `dbt_build`, in parallel. It exports only what the screens use:
  trending Top 20 (all 90 days of gold), event category trends for the last 30 days, label Top 20 (all 90 days of gold). Ties can push a date past 20 rows.
- `s3://<lake>/exports/gold/{trending_repos,activity_trends,label_usage}.json` + `manifest.json` (export time, data date, row counts).
  Data files are written first and the manifest last. Overwritten every time (idempotent).
- Athena returns strings, so only numeric columns are converted to numbers, decided by column name (so a label named `2024` isn't turned into a number).
- Cost: the three queries scan 4 KB together; the files total a few hundred KB.

## Decision 2: A read-only IAM user, `gh-archive-streamlit`
- One permission: `s3:GetObject` on `exports/*` in the lake bucket. Not even listing.
- If the key leaks, all it can see are the aggregates and insight text that the dashboard shows publicly anyway.
- The access key is created by a person with the CLI and put in Streamlit Secrets. Not created with Terraform (the secret key would remain in the state).

| Option | Why rejected |
|---|---|
| Option A: Streamlit queries Athena directly | Needs a broad key with Athena, Glue and S3 (result write) permissions, and every visit costs a query and a few seconds of waiting |
| Public bucket | No key, but the bucket address (with the account ID) is exposed, and anyone could download and cause transfer costs |

## Decision 3: Screens stay the same, following only renamed columns (ADR-019)
- Trending: the ranking basis and bar chart use `rolling_7d_contributors` (ADR-021). The column was added to the table.
- Labels: `label_applied_count` → `labeled_pr_count` (ADR-016).
- Insights: `exports/insights/latest.json`, shown with its "Data date".
- Sidebar "last updated": the data date and export time from `manifest.json`. v1 used the max timestamp of the staging table.
- Pipeline tab: changed to the new architecture (EventBridge → Lambda → S3 raw → MWAA Serverless dbt-athena → bronze/silver/gold → Claude → exports → Streamlit). The v1 bucket name (account ID) was removed.
- **The "Generate New Insight" button was removed.** It would require giving a file-reading app Athena permissions and a Claude key, and anyone could press it and spend money. Insights are generated automatically every day at 03:30 UTC.
- Cache 10 minutes (v1: 5 minutes). The files change once a day.

## Deployment
- A new Community Cloud app is connected to `streamlit_app.py` on this repository's main. Dependencies are in the root `requirements.txt` (Snowflake and anthropic removed, boto3 added).
- The v1 app (`gh-archive-dbt-jimin.streamlit.app`) stays connected to the v1 repository (v1 repository must not be modified). What to do with it is decided in step 7.

## What we accept
- Screen data changes once a day (v1 marts were daily too).
- One long-lived key to manage. If it leaks, `aws iam delete-access-key`, create a new one, and update only the Secrets.
