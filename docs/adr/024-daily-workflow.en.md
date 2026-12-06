# ADR-024: Daily workflow (MWAA Serverless): tasks, deployment, alerts

[한국어](024-daily-workflow.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-29)
- Related: ADR-003 (MWAA Serverless, private VPC + NAT), ADR-007 (compaction, snapshots), ADR-022 (incremental), ADR-023 (gold 90 days)
- Implementation: phase 3 PR 6 (`orchestration/mwaa/`, `infra/terraform/main/pipeline_workflow.tf`)

## Decision 1: Tasks = `dbt_build` → `maintain_tables` (no OPTIMIZE)

| Task | What it does |
|---|---|
| `dbt_build` | `dbt build --vars {start_day, end_day}`. raw → bronze → silver deletes and re-inserts only that day (ADR-022), the 4 gold marts are rebuilt for 90 days (ADR-023), 23 tests |
| `maintain_tables` | Sets `vacuum_max_snapshot_age_seconds = 604800` (7 days) on bronze_events, silver_events and silver_pr_labels and runs `VACUUM` |

Insights (Claude API) were added in PR 7 as a third task, `generate_insights` (ADR-025).

### Why OPTIMIZE was dropped (ADR-007 §3: "remove it if unnecessary after seeing real file counts")
File counts from Athena `$partitions` on 2026-11-29:

| Table | Date partitions | Data files per partition | Average size |
|---|---|---|---|
| bronze_events | 32 | 1 each | 430 MB |
| silver_events | 32 | 1 each | 114 MB |
| silver_pr_labels | 32 | 1 each | 0.1 MB |

Each day is written with a single append, so every partition has 1 file from the start. OPTIMIZE (BIN_PACK) has nothing to merge.
Re-running the same day doesn't add files either, because the DELETE removes the whole partition (still 1 after re-running 07-22, 0 delete files).
silver_pr_labels' daily file (0.1 MB) is small, but there's 1 per partition so it can't be merged across days, and reads open only 1 file thanks to the date filter.
→ **No OPTIMIZE.** Revisit if a change increases file counts (e.g. hourly increments).

### Why gold isn't VACUUMed
The gold marts are dbt `table`s, so every day a new table is created at a new location (`schema_table_unique`) and the old table and files are deleted.
Snapshots don't accumulate (confirmed 2026-11-29: after several rebuilds, each mart has 1 S3 location).

## Decision 2: Processing date = the day before the scheduled run, passed by the task straight to dbt
- Schedule: every day at 03:30 UTC (`daily.yaml`). The ingestion Lambda fetches the previous hour's file at :15 every hour, so the last of the next day's 00:00–02:00 files (late_hours), the 02:00 file, lands at 03:15. The job runs 15 minutes after that.
- Date = the day before `dag_run.run_after` (the scheduled time for a scheduled run). A retry is the same run, so it processes the same day again.
  Not left to dbt's default (the day before `run_started_at`): a retry after midnight could process a different day.
- To run another day by hand: run parameters `START_DAY`/`END_DAY` (`start-workflow-run --override-parameters`). They override Airflow params declared with empty defaults in `daily.yaml`.
  The API docs say they are "passed as environment variables", but in the first test (2026-11-29) they were neither in environment variables nor in `dag_run.conf` (though they appeared in the run record). So params were declared, and the code looks in params → conf → environment variables, in that order.
  Up to 31 days at once (1-hour task time limit). Longer backfills run dbt directly from the laptop.
- Retries: default (once, after 5 minutes). Both tasks give the same result when re-run (DELETE + append, VACUUM).

## Decision 3: Deployment = Terraform creates the workflow as a CloudFormation stack
- The hashicorp/aws provider has no MWAA Serverless resource. `AWS::MWAAServerless::Workflow` (CloudFormation) is created with a single `aws_cloudformation_stack`.
- Definition YAML: Terraform `aws_s3_object` uploads the repository file. Its version ID is passed to the stack, so changing the YAML changes the workflow.
  The etag is the file's md5, so `.gitattributes` pins LF (with Windows CRLF, plan would show a change every time).
- Code zip: built with `build_bundle.py` and uploaded by a person. Terraform reads **the current latest version ID** through a data source and passes it to the stack.
  Re-uploading only the zip and applying switches the workflow to the new code (spike: an S3 upload alone isn't picked up; an update is needed).
  Why CI doesn't build the zip: CI has a read-only role (ADR-020), and there's no reason to do a 28 MB build on every PR.
- The environment variable `LAKE_BUCKET` is set on the workflow. The dbt profile gets the bucket name (which contains the account ID) from it.
- No `start_date` in the YAML. MWAA Serverless accepts only "future dates" on create and update, so including one makes every later update fail.

### Options considered
| Option | Why rejected |
|---|---|
| `awscc` provider (`awscc_mwaaserverless_workflow`) | One more provider, and it's the same Cloud Control schema, so nothing gained |
| CLI scripts (`create-workflow`/`update-workflow`) | State stays outside Terraform, so plan can't show differences |
| CI builds and uploads the zip | CI would need write permissions |

## Decision 4: Alerts = failure event emails + a "no success in 26 hours" alarm, one dashboard
- MWAA Serverless sends run states to EventBridge (`aws.airflow-serverless`).
  - `Workflow Run Failed`, `Workflow Run Timeout` → SNS `gh-archive-ingest-alerts` (same topic as ingestion failures) → email.
  - `Workflow Run Succeeded` → log group `/aws/events/gh-archive-daily-runs` (90 days).
  - This is the only scheduled workflow in the account, so events aren't filtered by workflow ARN. Filter if more are added.
- To catch cases where no failure event arrives (schedule disabled, workflow can't even start because of a definition error), an alarm fires → email if the success rule's invocation count (`AWS/Events TriggeredRules`) is 0 for 26 hours.
  The alarm is in alarm state before the first success, so run it once by hand right after apply.
- Rewriting the SNS topic policy kept the default policy (account owner access, CloudWatch alarm path) and added permission for EventBridge to publish.
- Dashboard `gh-archive`: states of the 4 alarms, daily job successes and failures (per day), ingestion Lambda invocations and errors (per hour), Athena bytes scanned (per day), NAT CPU and status checks, daily job result logs (`PIPELINE_*RESULT`).
- ADR-003 "to confirm in phase 3" item 2 (failure alerts) closes when the first failure email arrives.

## What we accept
- Uploading the code zip is manual. Applying without uploading runs the old code (visible as no VersionId change in plan).
- The alarm depends on a single success event, so if the EventBridge event name changes, it will raise a false alarm (it rings, so nothing is silently missed).
