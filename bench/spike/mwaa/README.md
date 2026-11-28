# MWAA Serverless 스파이크 (#1 패키지 크기, #2 네트워크, #3 dbt 실행)

MWAA Serverless 워커에서 번들한 dbt-athena로 `dbt build`가 끝까지 도는지 확인한다.
결과는 `docs/spike/phase1-results.md`의 "#1~3 상세"에 적는다.

## 구성

| 파일 | 역할 |
|---|---|
| `build.sh` | `dist/mwaa_code.zip` 생성. dbt-core 1.12.0 + dbt-athena 1.11.2를 Python 3.12 / Linux x86_64 휠로 받아 `dbt_lib/`에 넣고, dbt_utils 1.3.0을 미리 넣는다 |
| `src/run_dbt.py` | PythonOperator가 부르는 함수 `check_network`(#2), `dbt_build`(#1, #3) |
| `src/gh_spike/` | 최소 dbt 프로젝트. 모델 1개(7월 22일 14시 → Iceberg 테이블), 테스트 3개 |
| `workflow.yaml` | 워크플로 정의 (`check_network` → `dbt_build`) |

zip 루트 구조: `run_dbt.py`, `.airflowignore`, `gh_spike/`, `dbt_lib/`.

## 왜 dbt를 하위 프로세스로 실행하나

MWAA Serverless는 **사전 설치 패키지가 번들보다 우선**한다. Airflow 3.0.6 환경의 protobuf는 4.25.8인데,
dbt-core 1.12는 protobuf 6 이상이 필요하다. 작업 프로세스 안에서 dbt를 부르면 사전 설치본 protobuf가 잡혀서 실패한다
(로컬 재현: `MessageToJson() got an unexpected keyword argument 'always_print_fields_with_no_presence'`).
그래서 `run_dbt.dbt_build`는 `PYTHONPATH=dbt_lib`를 준 하위 프로세스에서 dbtRunner를 실행한다.
PYTHONPATH가 site-packages보다 앞이라 번들이 먼저 잡히고, 번들에서 뺀 boto3/botocore는 사전 설치본(1.43.1)을 쓴다.

## 크기 줄이기 (250MB 한도)

pip로 그대로 받으면 280MB다. 다음을 빼서 비압축 106MB, zip 28MB가 된다.

- `bin/dbt-core-experimental-parser` (145MB): `--v2-parser`를 쓸 때만 실행되는 실험용 바이너리
- `boto3-stubs`, `botocore-stubs`: 타입 힌트 전용
- boto3, botocore, s3transfer, pyyaml: 사전 설치본이 우선이라 넣어도 쓰이지 않는다

`mypy_boto3_*`는 이름과 달리 dbt-athena가 실행 중에 import하므로 남긴다.

## 실행 순서 (사람이 실행, 비용 발생)

전제: AWS CLI v2가 `mwaa-serverless` 명령을 지원해야 한다 (`aws mwaa-serverless help`가 되는지 확인).

1. `infra/terraform/spike/terraform.tfvars`에 `create_mwaa = true`를 넣고 apply.
   스파이크 버킷(버전 관리 켜짐), Glue DB, workgroup, MWAA 실행 역할이 생긴다.
2. Athena 콘솔에서 `bench/spike/athena/01_raw_events_external.sql`을 다시 실행 (destroy 때 지워짐).
3. zip과 YAML을 올리고 워크플로를 만든 뒤 실행한다. 명령은 저장소 루트에서 PowerShell 기준:

```powershell
$TF = "infra/terraform/spike"
$B = terraform "-chdir=$TF" output -raw spike_bucket
$ROLE = terraform "-chdir=$TF" output -raw mwaa_role_arn

aws s3 cp bench/spike/mwaa/dist/mwaa_code.zip "s3://$B/code/mwaa_code.zip"
aws s3 cp bench/spike/mwaa/workflow.yaml "s3://$B/dags/gh_archive_spike_dbt.yaml"

# PowerShell의 따옴표 문제를 피하려고 JSON은 파일로 넘긴다
@{ Bucket = $B; ObjectKey = "dags/gh_archive_spike_dbt.yaml" } | ConvertTo-Json -Compress | Set-Content -Encoding ascii def.json
@{ S3Location = @{ Bucket = $B; ObjectKey = "code/mwaa_code.zip" } } | ConvertTo-Json -Compress | Set-Content -Encoding ascii code.json

aws mwaa-serverless create-workflow --region us-east-1 --name gh-archive-spike-dbt `
  --definition-s3-location file://def.json --code file://code.json --role-arn $ROLE
# 출력의 WorkflowArn을 복사해 둔다
$ARN = "<WorkflowArn>"

aws mwaa-serverless start-workflow-run --region us-east-1 --workflow-arn $ARN
# 출력의 RunId
aws mwaa-serverless get-workflow-run --region us-east-1 --workflow-arn $ARN --run-id "<RunId>"
```

4. 로그: CloudWatch Logs `/aws/mwaa-serverless/<ARN의 workflow/ 뒤 이름>/`.
   `SPIKE_NETWORK_RESULT`, `SPIKE_DBT_RESULT`로 시작하는 줄과 dbt 출력 전체를 결과로 옮긴다.
5. 끝나면 정리: `aws mwaa-serverless delete-workflow --region us-east-1 --workflow-arn $ARN`,
   `def.json`·`code.json` 삭제, 그리고 `terraform destroy`.

## 확인하는 것

| # | 질문 | 판단 근거 |
|---|---|---|
| 1 | dbt-core + dbt-athena가 250MB 안에 들어가고 워커에서 import되는가 | zip 크기, `dbt_build` 로그 첫 줄(dbt-core·protobuf 버전) |
| 2 | VPC 없이 Athena·Glue·S3를 부를 수 있는가, 인터넷은 되는가 | `SPIKE_NETWORK_RESULT`의 `aws_*`, `internet_*` |
| 3 | dbt-athena가 Iceberg 테이블을 만들고 테스트까지 통과하는가 | `SPIKE_DBT_RESULT` returncode 0, `dbt build` 요약(PASS 4) |

문서끼리 기본 네트워크 설명이 다르다 (시작 가이드: "VPC를 안 주면 인터넷 되는 기본 VPC" / 커스텀 코드 문서: "기본은 인터넷 없음"). #2가 이걸 실측으로 정한다.
