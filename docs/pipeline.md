# Pipeline

[한국어](pipeline.ko.md) · English

The daily pipeline that produces the data the benchmark measures. It runs on AWS without a laptop.
Why each part looks the way it does is in the ADRs linked below.

## Flow

| Step | What happens | Schedule | ADR |
|---|---|---|---|
| Ingestion | EventBridge triggers a Lambda that downloads the previous hour's GH Archive file and uploads it to `s3://<raw>/year=/month=/day=/hour=/`. Upload only, no transformation | Every hour at :15 | [002](adr/002-ingestion-eventbridge.en.md) |
| bronze | `bronze_events` (Iceberg). Common columns + `payload` kept as a JSON string, so silver can be rebuilt without downloading again | Daily | [004](adr/004-schema-bronze-silver.en.md) |
| silver | `silver_events` (only the columns benchmark queries use, `event_id` as string) and `silver_pr_labels` (one row per label). Partitioned by `day(created_at)` | Daily | [006](adr/006-silver-schema-and-partition.en.md) |
| gold | 4 marts (trending repos, contributor retention, activity trends (by event category), label usage), recomputed for the latest 90 days | Daily | [023](adr/023-gold-window.en.md) |
| Exports | gold marts written as JSON to `s3://<lake>/exports/gold/` | Daily | [026](adr/026-streamlit-reads-exports.en.md) |
| Insights | gold marts sent to the Claude API, summary written to `exports/insights/latest.json` | Daily | [025](adr/025-daily-insights.en.md) |
| Dashboard | Streamlit reads only the export files | On view | [026](adr/026-streamlit-reads-exports.en.md) |

Catalog: AWS Glue. Write engine: Athena through dbt-athena ([ADR-001](adr/001-write-engine-athena.en.md)).

## Incremental loads

dbt processes a date range (`start_day`, `end_day`, default yesterday). A pre-hook deletes that range, then the model appends it again,
so re-running a day gives the same result. Files from 00:00–02:00 of the next day are read too and filtered by `created_at`,
because a file's hour and its events' `created_at` can differ (the same event sometimes appears in two neighboring hourly files), so the day is decided by `created_at`, not the file path. bronze and silver ignore `--full-refresh` ([ADR-022](adr/022-dbt-athena-incremental.en.md)).

## Daily workflow

MWAA Serverless workflow `gh-archive-daily`, 03:30 UTC ([`orchestration/mwaa/daily.yaml`](../orchestration/mwaa/daily.yaml), [ADR-024](adr/024-daily-workflow.en.md)):

```
dbt_build ──┬─ maintain_tables    VACUUM, keep 7 days of snapshots
            ├─ export_gold        gold JSON for Streamlit
            └─ generate_insights  Claude API summary
```

- 03:30 is 15 minutes after the 02:00 file of the next day is ingested.
- No OPTIMIZE step: each day is written in one append, so every partition already has exactly one file ([ADR-024](adr/024-daily-workflow.en.md)).
  The benchmark later showed a side effect of this: that one file has a single row group (layout experiment E2, [results](phase5-layout-results.en.md)).
- Workers run in a private VPC. One NAT instance gives access to Athena, Glue and the Claude API; S3 goes through a free gateway endpoint ([ADR-003](adr/003-transform-orchestration-mwaa-serverless.en.md)).
- A failed run, or no successful run for 26 hours, sends an SNS email. So does ingestion that fails including its retries, or that has not run at all for 3 hours ([ADR-002](adr/002-ingestion-eventbridge.en.md)). CloudWatch dashboard: `gh-archive`.
- Code bundle: built with `orchestration/mwaa/build_bundle.py` and uploaded by hand. Deployment steps: [`orchestration/mwaa/README.en.md`](../orchestration/mwaa/README.en.md).
- Runbooks: [when the daily job fails](runbooks/daily-job-failure.en.md) (with the 2026-12-06 insights failure as a case), [when ingestion fails and an hourly file is missing](runbooks/ingest-failure.en.md), [restoring wrongly written data from Iceberg snapshots](runbooks/iceberg-restore.en.md).

## Infrastructure

All AWS resources are in Terraform ([`infra/terraform/`](../infra/terraform/), [ADR-020](adr/020-phase2-terraform-baseline.en.md)):
S3 state with native locking, raw and lake buckets, Glue databases, an Athena workgroup with a per-query scan limit, AWS Budgets alerts,
the ingestion Lambda and schedule, the workflow network and role, and the benchmark EC2 (created only with `create_bench_ec2=true`).
CI runs lint, tests and `terraform plan` through GitHub OIDC, with no stored AWS keys.

## Streamlit dashboard

`streamlit_app.py` reads only the JSON files the daily workflow writes to S3 `exports/` ([ADR-026](adr/026-streamlit-reads-exports.en.md)). The Benchmark tab is the exception: it reads a results file in this repository ([ADR-035](adr/035-benchmark-tab.en.md)).

Deploy to Streamlit Community Cloud (once):
1. Create a read-only key: `aws iam create-access-key --user-name gh-archive-streamlit` (Terraform `streamlit.tf` creates the user, which can only read `exports/*`)
2. share.streamlit.io → Create app → this repository, branch `main`, file `streamlit_app.py`
3. Advanced settings → Secrets:
   ```toml
   [aws]
   access_key_id = "..."
   secret_access_key = "..."
   bucket = "gh-archive-lake-<account ID>"
   ```

On a laptop: `$env:LAKE_BUCKET = terraform "-chdir=infra/terraform/main" output -raw lake_bucket`, then `streamlit run streamlit_app.py` (uses the default AWS CLI credentials).

## Snowflake (removed)

The previous version loaded the same data into Snowflake. Before removing it, Q1–Q4 were measured once on native Snowflake tables as a
"before" baseline ([ADR-008](adr/008-engine-scope.en.md)). Snowflake was removed on 2026-11-29 ([ADR-027](adr/027-remove-snowflake.en.md));
the baseline code and results stay in `bench/` for reference and can't be re-run.
