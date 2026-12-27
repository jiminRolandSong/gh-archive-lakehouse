# ADR-036: Watch the pipeline and the gold marts in Grafana Cloud

[한국어](036-grafana-dashboards.md) · English (translation; the Korean version is the source)

- Status: Proposed (2026-12-27, accepted when this PR is merged)
- Related: ADR-024 (daily job, CloudWatch dashboard and alarms), ADR-026 (Streamlit reads only exported JSON)
- Implementation: `infra/terraform/main/grafana.tf`, `grafana/dashboards/`

## Background
Pipeline status is only visible in the CloudWatch dashboard in the AWS console. The owner already uses Grafana Cloud for another project, so this project's status and data will be shown there too.

## Decision
1. **Two dashboards.** `GH Archive Pipeline` (CloudWatch metrics and logs) and `GH Archive Activity` (gold marts through Athena).
2. **Lend a role instead of creating an access key.** Grafana's AWS account assumes the `gh-archive-grafana` role (Grafana Assume Role). An external ID condition in the trust policy allows only this Grafana stack. The external ID is not a secret.
3. **Keep the readable scope narrow.** Logs: only the ingestion Lambda and daily job groups. Tables: gold only. Raw, bronze, silver and benchmark tables can't be read. The only place it can write is the query result location (`athena-results/grafana/`).
4. **A separate Athena workgroup.** `gh-archive-grafana` has a scan limit of 100 MB per query, and its scans don't mix with the daily job's metrics.
5. **Auto-refresh is off, and results of identical queries are reused for 60 minutes.** The data changes once a day. Result reuse applies only to the dashboards; the benchmark's "no result cache" rule is unchanged.
6. **Alerts stay with the CloudWatch alarms and SNS email.** The same alerts are not duplicated in Grafana.
7. **The JSON in the repository is the source of the dashboards.** Changes made on screen are exported and committed. Streamlit does not change.
8. **Both dashboards also have a public link (added 2026-12-27).** The README links to them without a login. Visitors can only run the saved queries. They can change the time range on Pipeline, but not on Activity. Public links don't support variables, so the NAT instance ID is written directly in the query. Bucket names (which contain the account ID) are read through a sum expression so they don't appear in responses.

| Option | Why rejected |
|---|---|
| Store an IAM user's access key in Grafana | One more long-lived key to manage and rotate |
| Share the existing `gh-archive` workgroup | Its limit is 10 GB per query, so a mistaken query costs more, and the scan metrics would mix |
| Manage dashboards with the Terraform Grafana provider | Adds a provider and a Grafana token (a secret) to CI and the state. Too much for two dashboards |

## Cost
- Athena: each query scans tens of KB at most, so the 10 MB minimum charge applies (about $0.00005). Opening the activity dashboard once runs 6 queries, about $0.0003.
- CloudWatch: the metrics API costs $0.01 per 1,000 metrics and Logs Insights $0.005 per GB scanned. The logs are around 1 MB, so opening the dashboard once costs less than $0.001.

## What we accept
- We trust Grafana Labs' AWS account. Deleting the `gh-archive-grafana` role cuts the connection.
- A public link runs the queries on each visit. Identical Athena queries reuse results for 60 minutes, but if traffic raises the cost, sharing is paused in Grafana.
- If the NAT instance is replaced, its ID in the dashboard must be updated.
- The JSON in the repository and the dashboards in Grafana are not synced automatically.
