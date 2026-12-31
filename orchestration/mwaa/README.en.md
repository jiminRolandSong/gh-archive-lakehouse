# MWAA Serverless daily workflow (ADR-003, ADR-024)

[한국어](README.md) · English

Every day at 03:30 UTC, after `dbt build` (replace yesterday + gold 90 days), three tasks run in parallel: `VACUUM` (7 days), insights (Claude API → S3 JSON, ADR-025), and the gold export for Streamlit (S3 JSON, ADR-026).
Workers start in a private VPC (`infra/terraform/main/pipeline_network.tf`) and reach the internet and AWS APIs through a NAT instance.
The workflow, alerts and dashboard are created by Terraform (`infra/terraform/main/pipeline_workflow.tf`).
This is a translation of the Korean original; if the two differ, the Korean version is the source.

| File | Role |
|---|---|
| `daily.yaml` | Workflow definition (dag-factory format). Terraform uploads it to the code bucket as `dags/gh_archive_daily.yaml` |
| `pipeline.py` | PythonOperator functions `dbt_build`, `maintain_tables`, `generate_insights`, `export_gold` |
| `../../insights/insights_generator.py` | The insights code itself. Included at the zip root |
| `build_bundle.py` | Builds the code zip → `dist/mwaa_code.zip` (pipeline.py + dbt project + dbt libraries) |
| `check_network.py`, `check_network.yaml` | Network check (PR 5, passed). Only used to check again |

## Deploy (run by a person, PowerShell, repository root)

After changing anything in the code zip (dbt models and macros, `pipeline.py`, `insights/insights_generator.py`), do steps 1–3. After changing only `daily.yaml`, do step 3 only.

```powershell
# 1. Build the code zip (Python 3.10 or later; pip downloads Linux wheels. dbt_utils is taken from dbt_packages/ if present)
python orchestration/mwaa/build_bundle.py

# 2. Upload (the bucket is versioned, so a new version is created)
$TF = "infra/terraform/main"
$B = terraform "-chdir=$TF" output -raw mwaa_bucket
aws s3 cp orchestration/mwaa/dist/mwaa_code.zip "s3://$B/code/mwaa_code.zip"

# 3. apply: the workflow switches to the latest zip version and YAML
terraform "-chdir=$TF" plan    # check that the Code VersionId of stack gh-archive-daily changes
terraform "-chdir=$TF" apply
```

On first creation the zip must already be in the bucket for plan to work (do step 2 first).

## Add the Claude API key (once, and when the key changes)

Insights read the key from the SSM SecureString `/gh-archive/anthropic-api-key` (ADR-025). It is not put in Terraform.
It is recommended to create a key just for this purpose in the Anthropic console (name e.g. `gh-archive-daily`) and set a usage limit on it.

```powershell
$k = Read-Host "Anthropic API key" -AsSecureString
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($k))
aws ssm put-parameter --region us-east-1 --name /gh-archive/anthropic-api-key --type SecureString --value $plain --overwrite
Remove-Variable plain, k
# check (shows only the version, not the value)
aws ssm get-parameter --region us-east-1 --name /gh-archive/anthropic-api-key --query "Parameter.[Name,Type,Version]"
```

Output: `s3://<lake bucket>/exports/insights/latest.json` and per date `exports/insights/date=YYYY-MM-DD/insight.json`. In the logs: `INSIGHT_RESULT`, `INSIGHT_TEXT`.
To try it once on the laptop: set `$env:ANTHROPIC_API_KEY` (or use SSM) and `$env:LAKE_BUCKET`, then run `.venv\Scripts\python insights/insights_generator.py`.

## Run by hand

```powershell
$ARN = terraform "-chdir=infra/terraform/main" output -raw daily_workflow_arn

# yesterday (same as the scheduled run)
aws mwaa-serverless start-workflow-run --region us-east-1 --workflow-arn $ARN

# other dates (both inclusive, up to 31 days). Overrides the params in daily.yaml (PIPELINE_RUN_DAYS_FROM in the log shows where they were read from)
@{ START_DAY = "2026-11-28"; END_DAY = "2026-11-28" } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\params.json"
aws mwaa-serverless start-workflow-run --region us-east-1 --workflow-arn $ARN --override-parameters "file://$env:TEMP\params.json"

# status (RunId from the output above)
aws mwaa-serverless get-workflow-run --region us-east-1 --workflow-arn $ARN --run-id "<RunId>"
```

- Logs: CloudWatch Logs `/aws/mwaa-serverless/gh-archive-daily`. Lines `PIPELINE_DBT_START`, `PIPELINE_DBT_RESULT`, `PIPELINE_MAINTAIN_RESULT`, `INSIGHT_RESULT`, `PIPELINE_EXPORT_RESULT`, and the full dbt output.
- Overview: CloudWatch → Dashboards → `gh-archive`.
- Failures and timeouts send an email. No success for 26 hours also sends an email (`gh-archive-daily-missed`). **Right after apply this alarm is in the alarm state, so run the workflow once.**
- Backfills longer than 31 days run on the laptop: `.venv\Scripts\dbt build --vars "{start_day: ..., end_day: ...}"`

## Network check (passed in PR 5; only to check again. Cost: a few cents)

This is the gate in ADR-003. All of the following must work. If not, switch to GitHub Actions as ADR-003 says.

| Check | Path |
|---|---|
| `aws_sts`, `aws_glue`, `aws_athena` | private subnet → NAT instance → internet gateway → AWS API |
| `aws_s3` | private subnet → S3 gateway endpoint |
| `internet_claude_api`, `internet_pypi` | private subnet → NAT instance → internet (a 401 or 404 response also counts as "reached") |

`aws_athena` actually runs `select 1` and checks that the result file is written to the lake bucket.

Prerequisite: `terraform apply` has created the VPC, NAT, role and code bucket. From the repository root, in PowerShell.

```powershell
$TF = "infra/terraform/main"
$B = terraform "-chdir=$TF" output -raw mwaa_bucket
$ROLE = terraform "-chdir=$TF" output -raw mwaa_role_arn
$SUBNETS = terraform "-chdir=$TF" output -json pipeline_subnet_ids | ConvertFrom-Json
$SG = terraform "-chdir=$TF" output -raw pipeline_security_group_id

# upload the code zip and the definition YAML
Compress-Archive -Force -Path orchestration/mwaa/check_network.py -DestinationPath "$env:TEMP\check_network.zip"
aws s3 cp "$env:TEMP\check_network.zip" "s3://$B/code/check_network.zip"
aws s3 cp orchestration/mwaa/check_network.yaml "s3://$B/dags/gh_archive_network_check.yaml"

# pass JSON as files to avoid PowerShell quoting problems (temp folder, not left in the repository)
@{ Bucket = $B; ObjectKey = "dags/gh_archive_network_check.yaml" } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\def.json"
@{ S3Location = @{ Bucket = $B; ObjectKey = "code/check_network.zip" } } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\code.json"
@{ SubnetIds = @($SUBNETS); SecurityGroupIds = @($SG) } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\net.json"

aws mwaa-serverless create-workflow --region us-east-1 --name gh-archive-network-check `
  --definition-s3-location "file://$env:TEMP\def.json" --code "file://$env:TEMP\code.json" `
  --network-configuration "file://$env:TEMP\net.json" --role-arn $ROLE
# WorkflowArn from the output
$ARN = "<WorkflowArn>"

aws mwaa-serverless start-workflow-run --region us-east-1 --workflow-arn $ARN
# RunId from the output. Check a few times until the status is SUCCESS/FAILED
aws mwaa-serverless get-workflow-run --region us-east-1 --workflow-arn $ARN --run-id "<RunId>"
```

Result: lines starting with `NETWORK_CHECK_RESULT` in CloudWatch Logs `/aws/mwaa-serverless/<name after workflow/ in the ARN>/`.

Delete it afterwards:

```powershell
aws mwaa-serverless delete-workflow --region us-east-1 --workflow-arn $ARN
Remove-Item "$env:TEMP\def.json", "$env:TEMP\code.json", "$env:TEMP\net.json", "$env:TEMP\check_network.zip"
```

Notes (confirmed in the spike):
- Right after the network is created it may not respond for a few minutes. The NAT instance takes 1–2 minutes after boot to install packages. Wait about 5 minutes after apply before running.
- If `create-workflow` argument names differ, check with `aws mwaa-serverless create-workflow help` (needs a recent AWS CLI v2).
