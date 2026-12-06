# ADR-003: Transform orchestration = MWAA Serverless + private VPC + NAT instance

[한국어](003-transform-orchestration-mwaa-serverless.md) · English (translation; the Korean version is the source)

- Status: **Accepted (2026-11-28)**. Condition: the NAT instance path is confirmed with a real job in phase 3. If it doesn't work, switch to GitHub Actions.
- History: proposed 2026-11-16 (conditional on a spike) → changed to once a day per ADR-015, fallback fixed as GitHub Actions → network setup added after the spike results, accepted 2026-11-28

## Background
- dbt transformations (on Athena) have to run on a schedule, independent of my laptop.
- Options considered: A keep local Airflow / B scheduled GitHub Actions / C MWAA Serverless / D docker compose on EC2 / Step Functions / (added after the spike) EventBridge + ECS Fargate
- I chose C because I wanted to keep Airflow while running it permanently inside AWS.

## Schedule
- **Once a day**: dbt build (incremental) → OPTIMIZE (yesterday's partition) → VACUUM (7 days) → Claude insights (ADR-015)

## Spike results (2026-11-28, `docs/spike/phase1-results.md` "#1–3 details")

| Pass criterion | Result |
|---|---|
| 1. dbt-core + dbt-athena fit in 250 MB of code | **Yes.** zip 28 MB (106 MB uncompressed). Plain pip gives 280 MB, so the experimental parser binary (145 MB), stubs and preinstalled packages are removed |
| 2. Call Athena, Glue and S3 without internet | **Not with the default network** (only S3 and STS reachable; Athena and Glue time out). **Works with a private VPC + interface endpoints** |
| 3. Run with dbt_utils without `dbt deps` | **Yes.** `dbt build` PASS 4 on the worker (Iceberg model 165,773 rows in 22.4 s + 3 tests) |
| 4. Retry and alert on failure | Retry confirmed (`up_for_retry`). **Alerts unconfirmed → phase 3** |
| 5. Monthly cost within the expected range | **Missed.** Task charges are small, but a fixed network cost appears (below) |

## Decision
1. **Run a once-a-day workflow on MWAA Serverless.** The workflow is YAML (dag-factory format); the code is passed as a zip.
2. **Workers run in a private VPC, with one NAT instance as the internet path.**
   - The insights step calls the Claude API (public internet), so endpoints alone are not enough. One NAT covers Athena, Glue, STS and the internet together.
   - S3 goes through a free gateway endpoint (saves NAT data charges).
   - No interface endpoints (6 × 2 AZs would be about $88 a month).
   - The docs recommend a NAT device per AZ, but for a once-a-day batch one NAT is enough. If the NAT dies, that day's job fails and shows up through retries and alerts.
3. **dbt runs as a subprocess from a PythonOperator.** The preinstalled protobuf 4.25.8 takes priority over the bundle, so calling dbt (which needs protobuf 6) inside the task process fails. The subprocess gets `PYTHONPATH=<bundle>`.

## Worker environment constraints (found in the spike, to respect during implementation)
- `/tmp` refuses writes. Writable: `/usr/local/airflow/dags` (where the code is unpacked), `/var/tmp`, `/dev/shm`. The dbt working folder is a subfolder that doesn't overlap the original project.
- Preinstalled: Airflow 3.0.6, protobuf 4.25.8, pydantic 2.11.7, boto3 1.43.1, Python 3.12. Bundling the same package doesn't help; the preinstalled one wins.
- YAML: `execution_timeout` can't be an integer (needs a timedelta), `catchup` is ignored. Code changes are not picked up by an S3 upload alone; `update-workflow` is needed.
- dbt-athena: Iceberg tables need unique paths → `s3_data_naming: schema_table_unique`.
- `use1-az3` in us-east-1 is not supported. Newly created endpoints and routes may not respond for a few minutes.

## Expected cost (us-east-1, rough, to be updated after measuring in phase 3)

| Item | Per month |
|---|---|
| NAT instance (t4g.nano + public IPv4 + disk) | about $7 |
| MWAA tasks (4 a day, 1–5 minutes each) | under $1 |
| S3 gateway endpoint, VPC | free |
| **Total** | **about $8** |

Other setups compared: interface endpoints only (no insights) about $44–88, NAT gateway about $33 + data, EventBridge + Fargate about $1 or less, GitHub Actions $0.
The VPC and NAT can be shared by other workflows and projects in the same account and region.

## What we accept
- About $7–8 a month more than the cheapest options (GitHub Actions, Fargate). Accepted as the price of keeping Airflow-based orchestration inside AWS.
- The NAT instance is managed by me (OS patches, replacement on failure). Automatic recovery (e.g. an Auto Scaling group of 1) to be considered in phase 3 Terraform.

## To confirm in phase 3
1. Do Athena, Glue, S3 and Claude API calls work through the NAT instance?
2. Failure alerts (job failure → email etc.)
3. Measured monthly cost

**If item 1 fails, switch to GitHub Actions** (AWS access via OIDC, Airflow only for local development and backfills).

## Rejected
- Step Functions: can't run dbt itself, so another place to run it (ECS or Lambda) is needed.
- Interface endpoints only: no internet for the insights step.
- NAT gateway: $25+ a month more than a NAT instance. A once-a-day batch doesn't need managed availability.

## Implementation (2026-11-29, phase 3 PR 5)
- Network `infra/terraform/main/pipeline_network.tf`: VPC `10.40.0.0/16` (separate from the benchmark EC2 VPC), 1 public subnet (NAT), 2 private subnets (excluding `use1-az3`), private default route → the NAT instance's network interface, S3 gateway endpoint. No interface endpoints.
- NAT instance: t4g.nano, Amazon Linux 2023 arm64, `source_dest_check = false`, public IPv4 at boot (an Elastic IP attached too late on first boot, so not used). `nat_user_data.sh` enables packet forwarding and MASQUERADE and saves them. **On t4g.nano (512 MB), dnf died from lack of memory (seen on first deploy), so a 1 GB swap is created first** (instead of upgrading to t4g.micro, about $3 a month difference). No SSH or inbound internet ports, IMDSv2 only. The AMI is chosen at creation and the instance is not replaced when it changes later (`ignore_changes`).
- **NAT recovery (decided):** two CloudWatch alarms. System status check failure → auto recover (same instance, IP and network interface on another host); instance status check failure → auto reboot. Both email the same SNS topic as ingestion failure alerts. Rejected: an Auto Scaling group of 1 (each replacement needs a mechanism to point the route at the new instance, which is complex).
- Execution role `gh-archive-pipeline-mwaa` (`pipeline_mwaa.tf`): logs, VPC network interfaces, read the code bucket, read raw, read/write/delete the lake (VACUUM), Athena (`gh-archive` workgroup), Glue (`gh_archive_*` DBs only).
- Code bucket `gh-archive-mwaa-<account ID>`: MWAA Serverless requires versioning on the definition and code bucket. The lake bucket has versioning off, so this is a separate bucket. Old versions deleted after 30 days.
- **Check 1 passed (2026-11-29):** ran the `orchestration/mwaa/check_network.py` workflow on the 2 private subnets + NAT instance. STS 0.03 s, S3 (gateway endpoint) 0.04 s, Glue `silver_events` 0.14 s, Athena `select 1` run and result write 1.16 s, Claude API (`api.anthropic.com`, 404 = reachable) 0.04 s, PyPI 200. Task 9 s, status SUCCESS. → **Proceed with MWAA Serverless (no switch to GitHub Actions).**
  - The first attempt failed because NAT setup ran out of memory, and the worker couldn't even send logs (CloudWatch Logs also goes out through the NAT). Passed after adding swap and recreating the NAT.
  - Remaining checks: 2 failure alerts, 3 measured monthly cost (after PR 6).
- Daily workflow (phase 3 PR 6): created as `AWS::MWAAServerless::Workflow` through a Terraform `aws_cloudformation_stack`. Task layout, deployment and failure alerts are in ADR-024.
