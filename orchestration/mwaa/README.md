# MWAA Serverless 매일 작업 (ADR-003)

매일 작업(dbt build → OPTIMIZE → VACUUM → 인사이트)을 MWAA Serverless로 돌린다.
워커는 사설 VPC(`infra/terraform/main/pipeline_network.tf`)에 뜨고, 인터넷과 AWS API는 NAT 인스턴스로 나간다.

| 파일 | 역할 |
|---|---|
| `check_network.py`, `check_network.yaml` | 네트워크 확인 (phase 3 PR 5). 손으로 한 번 실행하고 지운다 |
| (PR 6) 매일 워크플로, 코드 zip 빌드 | dbt 프로젝트 + dbt 라이브러리 묶음 (스파이크 `bench/spike/mwaa/build.sh` 방식) |

## 네트워크 확인 (사람이 실행, 비용: 몇 센트)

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
