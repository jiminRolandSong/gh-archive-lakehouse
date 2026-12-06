# ADR-020: Phase 2 Terraform baseline (state storage, scope of importing existing resources)

[한국어](020-phase2-terraform-baseline.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-28)
- Related: ADR-002 (ingestion), ADR-017 (benchmark EC2), ADR-018 (spike Terraform), ADR-019 (new repository, shared resources), CLAUDE.md §6

## Background
Phase 2 moves production resources into Terraform. Three things had to be decided first.
1. Where to keep state and how to lock it
2. Which existing resources (Lambda, EventBridge rule, raw bucket) to import
3. Region (design §8 "Lambda region")

State of existing resources checked on 2026-11-28 (read-only commands):

| Resource | State |
|---|---|
| Terraform | v1.17.2 |
| Lambda `gh-archive-ingestion` (us-east-1) | Container image (ECR `gh-archive-ingestion`), 600 s, 1024 MB, x86_64. Environment variables include the Snowflake password |
| raw bucket | Versioning off (never set), SSE-S3 (AES256), all 4 public access blocks on, no lifecycle rules |
| Hourly ingestion schedule | Not an EventBridge **rule** but an **EventBridge Scheduler schedule** `gh-archive-hourly` (group `default`, DISABLED). Scheduler calls the Lambda through an execution role, so the Lambda has no resource policy (`get-policy` → none). 0 EventBridge rules (`list-rules`) |
| ECR | The 2 repositories other than `gh-archive-ingestion` belong to other projects and are not managed |

## Decision

### 1. state = S3 bucket + S3 native locking
- `infra/terraform/bootstrap/` (local state) creates the state bucket `gh-archive-tfstate-<account ID>` once. Versioning, SSE-S3, public access block, HTTPS only, previous versions kept 90 days, `prevent_destroy`.
- `infra/terraform/main/` locks with `use_lockfile = true` in `backend "s3"` (Terraform 1.10+). No DynamoDB lock table.
- The bucket name (which contains the account ID) is not written in the public repository. It is passed with `terraform init -backend-config=backend.hcl`, and `backend.hcl` is gitignored.

### 2. The existing Lambda is not imported in phase 2
- Importing the Lambda would store its environment variables (including `SNOWFLAKE_PASSWORD`) in plain text in the state. Even with an encrypted bucket, anyone who can read the state (including the CI role) can see them.
- Instead, **phase 3 creates a new Lambda without Snowflake code using Terraform.** A Lambda with no secrets has no state problem. Deployment happens after the Snowflake baseline is measured, as in ADR-019.
- Until then the existing Lambda stays as a v1 resource. When querying Lambda details, pick fields with `--query` so environment variables aren't printed.
- This decision replaces the "import the Lambda in phase 2" parts of ADR-002 "Follow-ups" and the ADR-019 table.

### 3. What phase 2 imports and what it creates
| Target | Method | PR |
|---|---|---|
| state bucket | Created by bootstrap | 1 |
| raw bucket | Import. **Current settings moved into code as they are** (versioning off, AES256, public access block, no lifecycle) | 2 |
| lake bucket (Iceberg, Athena results), Glue DB, Athena workgroup (per-query scan limit), Budgets $20/month | Created | 2 |
| Benchmark EC2 (`create_bench_ec2` switch) | Reuses the spike code, `spike/` deleted | 3 |
| Existing Scheduler schedule `gh-archive-hourly` and its execution role | Import, **kept disabled** (enabled in phase 3) | 4 |
| GitHub OIDC provider + CI role `gh-archive-ci` | Created (plan is read-only, §5) | 5 |
| Private VPC and NAT instance for MWAA | Created in phase 3 (fixed cost while running) | — |

- Why raw bucket versioning stays off: the Lambda and `backfill.py` overwrite the same key (idempotent, ADR-002). With versioning, every overwrite would leave an old copy and only add storage charges, and the source can always be downloaded again from GH Archive.

### 4. Region = stay in us-east-1
- The raw bucket, Lambda and benchmark EC2 are all in us-east-1. Same region means S3 → EC2 transfer costs 0 (ADR-017). Moving to Seoul would require copying the July raw data and gain nothing.

### 5. CI = GitHub Actions + OIDC, plan reads only without locking (added 2026-11-28, PR 5)
- GitHub Actions assumes the `gh-archive-ci` role through OIDC, with no access keys. Only this repository's main pushes and PRs can assume it. The trust rule matches the ID-including format of the token `sub` (`repo:jiminRolandSong@124591008/gh-archive-lakehouse@1467174701:pull_request`). The name-only format was rejected (confirmed in CloudTrail on 2026-11-28). The workflow turns off session tags (`role-skip-session-tagging`).
- The role only has the read permissions `terraform plan` needs. For the raw and lake buckets it reads only settings, not objects. For the state bucket it only reads `main/terraform.tfstate`.
- plan runs with `-lock=false`. The initial plan was to grant "write the state lock file", but plan changes nothing, so there's no reason to lock, and the role can stay fully read-only. If plan runs while an apply is running, its result may be briefly off, but the next run corrects it.
- The account ID and budget email are passed as GitHub Secrets (`AWS_ACCOUNT_ID`, `BUDGET_EMAIL`). Secret values are masked in logs.
- ruff excludes the 6 Python files brought over unchanged from v1 until they are rewritten in phase 3 (`pyproject.toml`). sqlfluff is added in phase 3 because the v1 dbt models use Snowflake syntax.
- When a resource is added, the CI role also needs read permission for it, or plan fails.

## Options considered
| Option | Why rejected |
|---|---|
| Store a long-lived access key as a CI secret | A leaked key that never expires can keep being used. OIDC gives 1-hour temporary credentials |
| Keep state locally | CI (`terraform plan`) couldn't read the state |
| S3 + DynamoDB locking | From 1.10 S3 has native locking, so no extra table is needed (DynamoDB locking is being deprecated) |
| Import the existing Lambda with `lifecycle { ignore_changes = [environment] }` | Even with `ignore_changes`, the environment variable values are stored in the state |
| Move the password to Secrets Manager before importing the existing Lambda | Requires changing v1 code (ADR-019: don't modify v1). The Snowflake code is deleted in phase 3 anyway |
