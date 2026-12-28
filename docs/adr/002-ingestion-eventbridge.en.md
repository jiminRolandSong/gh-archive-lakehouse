# ADR-002: Ingestion trigger = EventBridge → Lambda (separated from Airflow)

[한국어](002-ingestion-eventbridge.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16)

## Background
- Today an Airflow DAG in local docker compose (`gh_archive_pipeline`, every hour at :05) calls a Lambda, and the Lambda both uploads to S3 and runs Snowflake `COPY INTO`.
- An EventBridge rule already exists but is disabled.
- Problem: when the laptop is off, ingestion stops and the data isn't updated.

## Decision
- Ingestion is separated from Airflow as **EventBridge schedule → Lambda → S3 raw**.
- `copy_into_snowflake` is removed from the Lambda, so the Lambda only "downloads a GH Archive file and uploads it to S3".
- The S3 path `raw/year=/month=/day=/hour=/` stays. The Athena external table reads this path as is.

## Rationale
- With ingestion and transformation separated, raw data keeps arriving even when transformation stops. The dbt incremental models catch up on the backlog.
- It re-enables a resource that already exists, so there is almost no extra work or cost. 24 calls a day is expected to cost under 1 dollar a month.

## Follow-ups
- Re-processing an hour the Lambda already uploaded must give the same result (idempotent). It overwrites the same S3 key, so this already holds.
- Re-processing failed hours: keep `backfill.py`. Failure alerts (Lambda error → CloudWatch alarm) are added in the Terraform phase.
- Import the EventBridge rule and the Lambda into Terraform.
  - Revised (2026-11-28, ADR-020): the Lambda is not imported, because secrets in its environment variables would end up in the state. In phase 3 a new upload-only Lambda is created with Terraform.

## Revision (2026-11-28, phase 3 PR `phase3-pr2-lambda`)
- **A new Lambda `gh-archive-raw-ingest` is created with Terraform.** The v1 Lambda `gh-archive-ingestion` is left alone and deleted in phase 3 step 7 (Snowflake removal), together with its ECR repository and the console-created schedule role. Nothing calls it until then.
- **Packaging = zip, no external packages.** Downloads with urllib (standard library) and uploads with boto3 (included in the Lambda runtime). Terraform `archive_file` packages `ingestion/lambda_function.py`, so no docker build or ECR is needed. Rejected: keeping the container image (build and push would remain a step outside Terraform).
- **Schedule = every hour at :15 (UTC).** GH Archive takes a few minutes to publish each hourly file. The Lambda computes "the previous hour" in UTC, so the schedule time zone is UTC too (previously: on the hour, America/New_York).
- **Retries:** a failed function run is retried twice by Lambda's async retry (about 1 and 2 minutes later); the schedule's 2 retries only cover failures to deliver the request to the Lambda.
- **Failure alerts:** if the Lambda errors 3 times in an hour (the first try + both retries fail), a CloudWatch alarm → SNS → email (same address as Budgets). A failed first try alone doesn't alert. Gaps are filled with `ingestion/backfill.py`.
- The execution role can only write, delete multipart pieces and check sizes (GetObject) under `raw/` in the raw bucket, and write logs. It has no delete permission (the raw bucket has no versioning and holds the July benchmark source data).

## Revision (2026-12-28)
- **An alert for stopped ingestion is added.** If the Lambda runs 0 times for 3 hours in a row, the alarm `gh-archive-ingest-stopped` → the same SNS topic → email. Another email arrives when it runs again. If the schedule is off or can't call the Lambda, there are 0 errors, so the failure alert above could not detect it.
- **Why 3 hours:** the Lambda runs once every hour. One late run doesn't trigger it, and in most cases there is still time to fill the gap before the next daily job. As of 2026-12-28, the last 28 days (672 hours) had no hour without a run.
