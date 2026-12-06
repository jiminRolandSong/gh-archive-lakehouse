# ADR-025: Daily insights = Athena gold → Claude API → S3 JSON, key in SSM

[한국어](025-daily-insights.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-29)
- Related: ADR-016 (label definition), ADR-021 (trending ranking), ADR-023 (gold 90 days), ADR-024 (daily job)
- Implementation: phase 3 PR 7 (`insights/insights_generator.py`, `orchestration/mwaa/`, `infra/terraform/main/`)

## Background
v1 insights read 3 Snowflake marts, asked the Claude API for a summary, and stored the result in the Snowflake table `mart_daily_insights`.
The first Streamlit tab reads that table. Phase 3 removes Snowflake, so reading, writing and key storage all change (same features, ADR-019).

## Decision 1: A third daily task, `generate_insights`
- Runs after `dbt_build`, in parallel with `maintain_tables`. It reads only gold, not the VACUUM targets (bronze, silver).
- Reads: 3 marts in Athena `gh_archive_gold`. Trending Top 10 for the latest data date (rank = `rolling_7d_contributors`),
  the last 7 days of events by category, and the label Top 10 for the latest date (`labeled_pr_count`). The three queries scan 4 KB together.
- The prompt keeps v1's and adds only the renamed columns and "don't guess at what's not in the data".
  November's source data lacks PushEvent and others (issue #326), and this keeps the model from inventing empty categories.
- On failure the task fails and the existing failure email goes out (ADR-024). Data loading has already finished, so it's unaffected.

## Decision 2: Storage = S3 JSON (lake bucket `exports/insights/`)
- `exports/insights/date=YYYY-MM-DD/insight.json` and `exports/insights/latest.json`. The date is the marts' latest data date, not the run date.
- Contents: date, creation time, model, token usage, body, and all the data passed to the model (so "why did it write this" can be checked later).
- Re-running the same day overwrites (idempotent). The per-date files become the history.
- Streamlit switches to reading `latest.json` in step 6 (the same approach as option B, which also exports gold to files).

| Option | Why rejected |
|---|---|
| Iceberg table `gh_archive_gold.daily_insights` | Needs an INSERT query and table management for one row a day, and Streamlit would end up needing it exported to a file anyway |

## Decision 3: API key = SSM Parameter Store SecureString `/gh-archive/anthropic-api-key`
- The value is set by a person with the CLI. Not in Terraform (the key would remain in plain text in the state).
- The execution role gets only `ssm:GetParameter` on that one parameter and `kms:Decrypt` via SSM (AWS managed key aws/ssm).
- When running on the laptop, the environment variable `ANTHROPIC_API_KEY` is used if present.

| Option | Comparison |
|---|---|
| **SSM SecureString (chosen)** | Free. Version history. This key changes only when a person changes it |
| Secrets Manager | $0.40 per secret per month. Its strengths are automatic rotation and cross-account sharing, unneeded for one API key |
| Workflow environment variable | The value remains in plain text in the CloudFormation template and Terraform state |

## Decision 4: Model = `claude-sonnet-5-5`, HTTPS without the anthropic package
- The latest version of v1's model (Sonnet 4.6). Terraform variable `claude_model` → workflow environment variable `CLAUDE_MODEL`, so it can be changed with just an apply.
- Cost: about 3 thousand input tokens and 500 output tokens, once a day → under 1 dollar a month.
- The Messages API is called directly with `urllib`. The anthropic package isn't preinstalled on the worker, and adding it could bring dependencies like httpx
  that clash with preinstalled packages (pydantic etc.). It's a single call, so it stays short without the package.

## What we accept
- Insights always summarize "the latest data date". Re-running an old date by hand still produces insights for the latest date.
- `latest.json` is overwritten by the last run. gold never changes because of old-date data (ADR-023, based on data date), so this isn't a problem.
- The v1 Airflow DAG (`airflow/dags/gh_archive_daily_insights.py`) and Streamlit's "generate now" button call old functions and break.
  Both already don't work because of the Snowflake connection; they are cleaned up in step 6 (Streamlit) and step 7 (Snowflake removal).
