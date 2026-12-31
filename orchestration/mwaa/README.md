# MWAA Serverless 매일 작업 (ADR-003, ADR-024)

한국어 · [English](README.en.md)

매일 03:30 UTC에 `dbt build`(어제 하루 교체 + gold 90일) 뒤 세 작업을 나란히 돌린다: `VACUUM`(7일), 인사이트(Claude API → S3 JSON, ADR-025), Streamlit용 gold 내보내기(S3 JSON, ADR-026).
워커는 사설 VPC(`infra/terraform/main/pipeline_network.tf`)에 뜨고, 인터넷과 AWS API는 NAT 인스턴스로 나간다.
워크플로·알림·대시보드는 Terraform(`infra/terraform/main/pipeline_workflow.tf`)이 만든다.

| 파일 | 역할 |
|---|---|
| `daily.yaml` | 워크플로 정의 (dag-factory 형식). Terraform이 코드 버킷 `dags/gh_archive_daily.yaml`로 올린다 |
| `pipeline.py` | PythonOperator 함수 `dbt_build`, `maintain_tables`, `generate_insights`, `export_gold` |
| `../../insights/insights_generator.py` | 인사이트 본체. zip 루트에 함께 들어간다 |
| `build_bundle.py` | 코드 zip 빌드 → `dist/mwaa_code.zip` (pipeline.py + dbt 프로젝트 + dbt 라이브러리) |
| `check_network.py`, `check_network.yaml` | 네트워크 확인 (PR 5, 통과). 다시 확인할 때만 쓴다 |

## 배포 (사람이 실행, PowerShell, 저장소 루트)

코드 zip에 들어가는 것(dbt 모델·매크로, `pipeline.py`, `insights/insights_generator.py`)을 바꿨을 때는 1~3, `daily.yaml`만 바꿨을 때는 3만 한다.

```powershell
# 1. 코드 zip 빌드 (Python 3.10 이상, pip가 Linux용 휠을 받는다. dbt_utils는 dbt_packages/에 있으면 그걸 쓴다)
python orchestration/mwaa/build_bundle.py

# 2. 업로드 (버전 관리 버킷이라 새 버전이 생긴다)
$TF = "infra/terraform/main"
$B = terraform "-chdir=$TF" output -raw mwaa_bucket
aws s3 cp orchestration/mwaa/dist/mwaa_code.zip "s3://$B/code/mwaa_code.zip"

# 3. apply: 워크플로가 최신 zip 버전과 YAML로 바뀐다
terraform "-chdir=$TF" plan    # 스택 gh-archive-daily의 Code VersionId가 바뀌는지 본다
terraform "-chdir=$TF" apply
```

처음 만들 때는 zip이 버킷에 있어야 plan이 된다 (2를 먼저).

## Claude API 키 넣기 (처음 한 번, 키를 바꿀 때)

인사이트가 SSM SecureString `/gh-archive/anthropic-api-key`에서 키를 읽는다 (ADR-025). Terraform에는 넣지 않는다.
Anthropic 콘솔에서 이 용도 전용 키를 만들고(이름 예: `gh-archive-daily`) 사용 한도를 걸어 두는 것을 권한다.

```powershell
$k = Read-Host "Anthropic API key" -AsSecureString
$plain = [Runtime.InteropServices.Marshal]::PtrToStringAuto([Runtime.InteropServices.Marshal]::SecureStringToBSTR($k))
aws ssm put-parameter --region us-east-1 --name /gh-archive/anthropic-api-key --type SecureString --value $plain --overwrite
Remove-Variable plain, k
# 확인 (값은 보이지 않고 버전만)
aws ssm get-parameter --region us-east-1 --name /gh-archive/anthropic-api-key --query "Parameter.[Name,Type,Version]"
```

결과: `s3://<lake 버킷>/exports/insights/latest.json`, 날짜별 `exports/insights/date=YYYY-MM-DD/insight.json`. 로그의 `INSIGHT_RESULT`, `INSIGHT_TEXT`.
노트북에서 한 번 돌려 보기: `$env:ANTHROPIC_API_KEY`(또는 SSM)와 `$env:LAKE_BUCKET`을 두고 `.venv\Scripts\python insights/insights_generator.py`.

## 손으로 실행

```powershell
$ARN = terraform "-chdir=infra/terraform/main" output -raw daily_workflow_arn

# 어제 하루 (예약 실행과 같음)
aws mwaa-serverless start-workflow-run --region us-east-1 --workflow-arn $ARN

# 다른 날짜 (둘 다 포함, 최대 31일). daily.yaml의 params를 덮어쓴다 (로그의 PIPELINE_RUN_DAYS_FROM에 어디서 읽었는지 나온다)
@{ START_DAY = "2026-11-28"; END_DAY = "2026-11-28" } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\params.json"
aws mwaa-serverless start-workflow-run --region us-east-1 --workflow-arn $ARN --override-parameters "file://$env:TEMP\params.json"

# 상태 (RunId는 위 출력)
aws mwaa-serverless get-workflow-run --region us-east-1 --workflow-arn $ARN --run-id "<RunId>"
```

- 로그: CloudWatch Logs `/aws/mwaa-serverless/gh-archive-daily`. `PIPELINE_DBT_START`, `PIPELINE_DBT_RESULT`, `PIPELINE_MAINTAIN_RESULT`, `INSIGHT_RESULT`, `PIPELINE_EXPORT_RESULT` 줄과 dbt 출력 전체.
- 한눈에 보기: CloudWatch → 대시보드 → `gh-archive`.
- 실패·시간 초과는 메일이 온다. 26시간 동안 성공이 없어도 메일이 온다 (`gh-archive-daily-missed`). **apply 직후에는 이 알람이 울린 상태이므로 한 번 실행해 둔다.**
- 31일보다 긴 백필은 노트북에서: `.venv\Scripts\dbt build --vars "{start_day: ..., end_day: ...}"`

## 네트워크 확인 (PR 5에서 통과, 다시 확인할 때만. 비용: 몇 센트)

ADR-003의 관문이다. 다음이 모두 되어야 한다. 안 되면 ADR-003대로 GitHub Actions로 바꾼다.

| 확인 | 경로 |
|---|---|
| `aws_sts`, `aws_glue`, `aws_athena` | 사설 서브넷 → NAT 인스턴스 → 인터넷 게이트웨이 → AWS API |
| `aws_s3` | 사설 서브넷 → S3 게이트웨이 엔드포인트 |
| `internet_claude_api`, `internet_pypi` | 사설 서브넷 → NAT 인스턴스 → 인터넷 (401·404 응답도 "닿음") |

`aws_athena`는 `select 1`을 실제로 실행해 결과 파일을 lake 버킷에 쓰는 것까지 본다.

전제: `terraform apply`로 VPC·NAT·역할·코드 버킷이 있다. 저장소 루트, PowerShell 기준.

```powershell
$TF = "infra/terraform/main"
$B = terraform "-chdir=$TF" output -raw mwaa_bucket
$ROLE = terraform "-chdir=$TF" output -raw mwaa_role_arn
$SUBNETS = terraform "-chdir=$TF" output -json pipeline_subnet_ids | ConvertFrom-Json
$SG = terraform "-chdir=$TF" output -raw pipeline_security_group_id

# 코드 zip과 정의 YAML 올리기
Compress-Archive -Force -Path orchestration/mwaa/check_network.py -DestinationPath "$env:TEMP\check_network.zip"
aws s3 cp "$env:TEMP\check_network.zip" "s3://$B/code/check_network.zip"
aws s3 cp orchestration/mwaa/check_network.yaml "s3://$B/dags/gh_archive_network_check.yaml"

# PowerShell의 따옴표 문제를 피하려고 JSON은 파일로 넘긴다 (임시 폴더, 저장소에 남기지 않음)
@{ Bucket = $B; ObjectKey = "dags/gh_archive_network_check.yaml" } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\def.json"
@{ S3Location = @{ Bucket = $B; ObjectKey = "code/check_network.zip" } } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\code.json"
@{ SubnetIds = @($SUBNETS); SecurityGroupIds = @($SG) } | ConvertTo-Json -Compress | Set-Content -Encoding ascii "$env:TEMP\net.json"

aws mwaa-serverless create-workflow --region us-east-1 --name gh-archive-network-check `
  --definition-s3-location "file://$env:TEMP\def.json" --code "file://$env:TEMP\code.json" `
  --network-configuration "file://$env:TEMP\net.json" --role-arn $ROLE
# 출력의 WorkflowArn
$ARN = "<WorkflowArn>"

aws mwaa-serverless start-workflow-run --region us-east-1 --workflow-arn $ARN
# 출력의 RunId. 상태가 SUCCESS/FAILED가 될 때까지 몇 번 본다
aws mwaa-serverless get-workflow-run --region us-east-1 --workflow-arn $ARN --run-id "<RunId>"
```

결과: CloudWatch Logs `/aws/mwaa-serverless/<ARN의 workflow/ 뒤 이름>/`에서 `NETWORK_CHECK_RESULT`로 시작하는 줄.

끝나면 지운다:

```powershell
aws mwaa-serverless delete-workflow --region us-east-1 --workflow-arn $ARN
Remove-Item "$env:TEMP\def.json", "$env:TEMP\code.json", "$env:TEMP\net.json", "$env:TEMP\check_network.zip"
```

주의 (스파이크에서 확인):
- 네트워크를 새로 만든 직후 몇 분은 응답하지 않을 수 있다. NAT 인스턴스는 부팅 뒤 패키지 설치까지 1~2분 걸린다. apply 후 5분쯤 기다렸다 실행한다.
- `create-workflow`의 인자 이름이 다르면 `aws mwaa-serverless create-workflow help`로 확인한다 (AWS CLI v2 최신 필요).
