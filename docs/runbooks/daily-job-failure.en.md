# Runbook: when the daily job fails

[한국어](daily-job-failure.md) · English

What to do, in order, when the daily job `gh-archive-daily` (MWAA Serverless, 03:30 UTC) fails (ADR-024).
A person runs the commands. Re-running costs a little in Athena and Claude API usage (a few cents).
This is a translation of the Korean original; if the two differ, the Korean version is the source.

## 0. How you find out
- SNS email: on a failed or timed-out run, or when there has been no success for 26 hours (alarm `gh-archive-daily-missed`)
- CloudWatch dashboard `gh-archive`

## 1. Find which task failed
The 4 tasks run as `dbt_build` → (`maintain_tables`, `export_gold`, `generate_insights` in parallel). A failed task is retried once after 5 minutes.

```powershell
$ARN = terraform "-chdir=infra/terraform/main" output -raw daily_workflow_arn
aws mwaa-serverless list-workflow-runs --region us-east-1 --workflow-arn $ARN
```

In CloudWatch Logs `/aws/mwaa-serverless/gh-archive-daily`, open the log streams of the failed run, `run_id=<RunId>`. Each task has its own stream (`task_id=<task>/attempt=<n>.log`).
The result lines show how far the run got.

| Task | Line printed on success | Impact if it fails |
|---|---|---|
| `dbt_build` | `PIPELINE_DBT_RESULT ... "returncode": 0` | That day's bronze, silver and gold are not updated. The other three tasks don't run |
| `maintain_tables` | `PIPELINE_MAINTAIN_RESULT` | Cleaning old snapshots is a day late. No effect on the data |
| `export_gold` | `PIPELINE_EXPORT_RESULT` | Streamlit shows the previous day's files |
| `generate_insights` | `INSIGHT_RESULT` | No insight file for that day. `latest.json` is the previous day's |

## 2. Fix the cause
- If it is a code problem, fix it in a PR, merge, and deploy with steps 1–3 of the [MWAA deployment procedure](../../orchestration/mwaa/README.en.md) (build zip → upload → apply).
- **Right after apply, the `gh-archive-daily-missed` alarm is in the alarm state.** It clears only after one run in step 3.
- If it looks temporary (network, a transient API error), skip the fix and go to step 3.

## 3. Re-run that day
Every task gives the same result when re-run: dbt deletes and re-inserts that date range (ADR-022), and the exports and insights overwrite the same files.
Run with the date the failed run was processing (`PIPELINE_DBT_START days=` in the log).

```powershell
@{ START_DAY = "YYYY-MM-DD"; END_DAY = "YYYY-MM-DD" } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\params.json"
aws mwaa-serverless start-workflow-run --region us-east-1 --workflow-arn $ARN --override-parameters "file://$env:TEMP\params.json"
aws mwaa-serverless get-workflow-run --region us-east-1 --workflow-arn $ARN --run-id "<RunId>"   # repeat until SUCCESS
```

- If several days are behind, run START_DAY to END_DAY in one go (up to 31 days). For longer ranges, run `dbt build --vars "{start_day: ..., end_day: ...}"` on the laptop.
- Insights and exports are built from the latest date in gold. An insight for a past date can't be made later, so re-run before the next scheduled run.

## 4. Verify
- Run status `SUCCESS`, and all 4 result lines from the table in step 1 are present
- `aws s3 ls s3://<lake bucket>/exports/insights/` shows `date=<that day>/insight.json`, and the time of `latest.json` has changed
- The `gh-archive-daily-missed` alarm returns to `OK` (the alarm looks at the metric in 1-hour periods, so this can take a little over an hour after the success)

## Case: insights failure on 2026-12-06
- **What happened:** the scheduled 03:30 UTC run (RunId `m0uyzyHD46LgeWs`, processing 2026-12-05) FAILED. `dbt_build` (PASS=29 WARN=1 ERROR=0), `maintain_tables` and `export_gold` succeeded; only `generate_insights` failed, both attempts, with `RuntimeError: Claude API returned no text: stop_reason=max_tokens`.
- **Impact:** data and the Streamlit exports were fine. There is no insight file for 2026-12-05, and `latest.json` is from 12-04.
- **Cause and fix:** the response ended at `max_tokens` 1024 without any text. `max_tokens` was raised to 4096, and a response that ends without text now logs its block types and usage (PR #43). A new code zip was uploaded and the workflow updated at 08:20 UTC (from the S3 code version and workflow modification times. This looks like the PR #43 deployment; a successful run in step 3 confirms it).
- **After apply:** `gh-archive-daily-missed` has been in ALARM since 08:22 UTC (the expected state from step 2).
- **Re-run (step 3):** run by hand for 2026-12-05 at 09:42 UTC (RunId `GQNKTWofqHLMQLp`). SUCCESS after 200 seconds.
- **Verification (step 4):** all 4 result lines present (`PIPELINE_DBT_RESULT` returncode 0, `PIPELINE_EXPORT_RESULT`, `INSIGHT_RESULT` insight_date 2026-12-05, `PIPELINE_MAINTAIN_RESULT`). `exports/insights/date=2026-12-05/insight.json` and `latest.json` were written at 09:45:57 UTC. Insights succeeded with the deployed code, which also confirms the PR #43 deployment.
- **Alarm:** `gh-archive-daily-missed` returned to OK at 10:22 UTC, about 36 minutes after the success (09:46). The success metric landed in the 09:00\~10:00 hourly period, and the alarm evaluated it only after that period ended.
- **Lesson:** running once right after the deployment (apply) would have avoided the alarm and recovered the insight the same day. Keep "run once right after apply" from step 2 as the last step of every deployment.
