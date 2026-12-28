# Runbook: when ingestion fails and an hourly file is missing

[한국어](ingest-failure.md) · English

How to fill the missing hour and reprocess the days it belongs to, when the hourly ingestion Lambda `gh-archive-raw-ingest` has failed including its retries (ADR-002, 022).
A person runs the commands. This costs a little in Lambda and Athena usage (a few cents). **It has not been used on a real ingestion failure yet.**
This is a translation of the Korean original; if the two differ, the Korean version is the source.

## 0. How you find out
- SNS email: the `gh-archive-ingest-failed` alarm, sent when the Lambda errors 3 times within an hour (first try + 2 retries).
- SNS email: the `gh-archive-ingest-stopped` alarm, sent when the Lambda has not run at all for 3 hours in a row. There is no error log, so first check that the EventBridge Scheduler schedule `gh-archive-hourly` is enabled. An OK email arrives when it runs again.
- `Files ingested (24 h)` in the Grafana dashboard `GH Archive Pipeline` is below 23.
- **The daily job does not report this problem.** If an hourly file is missing, dbt reads the files that exist and succeeds. That day's counts are simply too low.

## 1. Find which hour is missing and why
In CloudWatch Logs `/aws/lambda/gh-archive-raw-ingest`, open the errors from around the time of the email. The Lambda fetches the **previous hour's** file at 15\~20 minutes past every hour (UTC). For example, if it failed at 07:15, the missing file is hour 06.

Check which files were uploaded for that day. Once the day is over there should be 24, from `hour=00` to `hour=23`.

```powershell
aws s3 ls "s3://<raw bucket>/raw/year=YYYY/month=MM/day=DD/" --recursive
```

| Error | Meaning | What to do |
|---|---|---|
| `HTTP Error 404` | GH Archive has not published that hour yet | Step 2 a few hours later. If it stays 404, the source doesn't have that hour |
| Timeout, connection error, `크기 불일치` (size mismatch) | The download was cut off | Step 2 right away |
| No error log (`ingest-stopped` email) | The schedule is off or could not call the Lambda | Check it with `aws scheduler get-schedule --region us-east-1 --name gh-archive-hourly`, fix it in Terraform, then step 2 |
| `AccessDenied` or another permission error | The role or bucket settings changed | Fix it in Terraform, then step 2 |

## 2. Fill the missing hour
```powershell
python ingestion/backfill.py YYYY-MM-DD              # one day
python ingestion/backfill.py YYYY-MM-DD YYYY-MM-DD   # start and end day (both inclusive)
```

- It downloads all 24 hours of the day (UTC) again. Hours that already exist are overwritten under the same key, so the result is the same. Hours that are not over yet are skipped.
- It is done when the last line says `24/24 성공` (24/24 succeeded; for today, the number of finished hours). An hour with a `FAIL` line is still missing.
- If `FAIL` appears 3 or more times within an hour, another `gh-archive-ingest-failed` email may arrive. The backfill caused it.

## 3. Reprocess the affected days
At 03:30 UTC the daily job reads the previous day's 24 files and **hours 0\~2 of the current day** (for events that arrive late, `late_hours`). So the days to reprocess depend on the missing hour.

| Missing hour (UTC) | Days to reprocess |
|---|---|
| Day D, hours 03\~23 | D |
| Day D, hours 00\~02 | D-1 and D |

- If you filled the hour before the scheduled run that processes that day (03:30 UTC the next day), there is nothing to re-run.
- If the day was already processed, run the command in step 3 of the [daily job failure runbook](daily-job-failure.en.md) with START_DAY and END_DAY. Only those days change in bronze and silver. Gold and the export files are recalculated for the last 90 days, so they are corrected too.
- The insight is rewritten for the latest date in gold. Insights for past dates are not corrected.

## 4. Verify
- All 24 files are listed by `aws s3 ls` from step 1.
- The re-run is `SUCCESS` and its log has `PIPELINE_DBT_RESULT ... "returncode": 0`.
- In Streamlit or Grafana `GH Archive Activity`, that day's counts look similar to the days around it.
