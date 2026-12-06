# ADR-027: Remove Snowflake (phase 3 step 7)

[한국어](027-remove-snowflake.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-29)
- Related: ADR-008, 015 (Snowflake only up to baseline measurement), ADR-019 (new repository), ADR-020 (v1 Lambda not imported), ADR-024–026
- Procedure: `docs/runbooks/remove-snowflake.md`

## Background
The Snowflake baseline (Q1–Q4) was measured on 2026-11-28 (PR #6, `bench/results/snowflake_native_M_20261128T063423Z.jsonl`).
Ingestion, transformation, insights and the dashboard have all moved to S3 + Iceberg + Athena (PRs #7–#13), so nothing in the pipeline reads or writes Snowflake.

## Decision
1. **On the Snowflake side, delete every GH Archive object.** The `GH_ARCHIVE` database (RAW, dbt_jimin_dev, BENCH schemas), `BENCH_WH` and `COMPUTE_WH`,
   the `TRANSFORMER` role, the v1 S3 integration and the measurement key pair. The account and the login user remain.
2. **Delete the v1 resources in AWS.** The v1 Lambda `gh-archive-ingestion` (with the Snowflake password in its environment variables) + its log group, ECR `gh-archive-ingestion`,
   the v1 Lambda role, the console-created v1 schedule role, `gh-archive-snowflake-role` (a role trusting the Snowflake account with `AmazonS3FullAccess`),
   and 3 log groups from earlier test workflows. They were created outside Terraform, so they are deleted with the CLI.
3. **Delete `airflow/` from the repository.** The 2 v1 DAGs call the v1 Lambda and Snowflake and don't work. The daily job runs on MWAA Serverless.
   The originals remain in the v1 repository. This changes ADR-019's "keep for local development and backfills": backfills run dbt directly from the laptop.
4. **Keep the baseline measurement code and results.** `bench/engines/snowflake_native.py`, `bench/config/snowflake_native.toml`, `bench/layouts/snowflake_native/`,
   `bench/queries/v1/snowflake/`, `bench/results/snowflake_native_*`, `tests/test_snowflake_native.py`.
   - They are the source of the results, and they hold the query logic and the result hash normalization (`result_fingerprint`) that the other engines' SQL in phase 4 must follow.
   - They can't be run again (marked at the top of each file). snowflake-connector is in no requirements file; it was installed separately for the measurement.
5. **Delete the v1 Streamlit app.** Without Snowflake it only shows an error screen. The v1 repository (code, README, screenshots) keeps the v1 record.

## What we accept
- The Snowflake baseline can't be re-measured. The measurement conditions (X-Small, result cache off, cold/warm definitions) remain in the result file metadata, PR #6 and ADR-021.
- The database can be restored with `undrop` only within its retention period (default 1 day).
