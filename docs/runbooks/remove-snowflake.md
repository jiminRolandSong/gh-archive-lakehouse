# Snowflake 제거 절차 (3단계 7번, ADR-027)

사람이 실행한다. 순서대로 하고, 각 단계의 확인 결과를 남긴다.
파이프라인은 이미 Snowflake를 쓰지 않는다 (수집 Lambda `gh-archive-raw-ingest`, 매일 작업 `gh-archive-daily`, Streamlit은 S3 내보내기 파일).

## 1. Snowflake (Snowsight 워크시트, ACCOUNTADMIN)

먼저 무엇이 있는지 본다. 결과에서 GH Archive용 이름만 아래 2번에 넣는다.

```sql
use role accountadmin;
show databases;
show warehouses;
show roles;
show integrations;        -- v1 S3 연동(storage integration) 이름 확인
show users;
```

지운다. `GH_ARCHIVE` 데이터베이스를 지우면 그 안의 스키마(RAW, dbt_jimin_dev, BENCH)와 스테이지·테이블이 함께 지워진다.

```sql
use role accountadmin;
drop database if exists GH_ARCHIVE;
drop warehouse if exists BENCH_WH;
drop warehouse if exists COMPUTE_WH;          -- 다른 용도로 쓰고 있으면 남긴다
drop role if exists TRANSFORMER;               -- show roles 결과에 있을 때
drop integration if exists <v1 S3 연동 이름>;   -- show integrations 결과의 이름
alter user AANGAVA1117 unset rsa_public_key;   -- 기준값 측정용 키 쌍 해제
```

- 되돌리기: 데이터베이스는 보존 기간(기본 1일) 안에 `undrop database GH_ARCHIVE;`로 살릴 수 있다.
- 로그인 사용자(AANGAVA1117)와 계정은 남긴다.
- v1 Lambda 환경 변수에 Snowflake 비밀번호가 평문으로 있었다. 그 비밀번호가 로그인 비밀번호라면 Snowsight에서 바꾼다.

노트북에서 키 파일을 지운다:

```powershell
Remove-Item "$env:USERPROFILE\.snowflake\bench_rsa_key.p8", "$env:USERPROFILE\.snowflake\bench_rsa_key.pub" -ErrorAction SilentlyContinue
```

## 2. AWS (PowerShell, us-east-1)

2026-11-29에 확인한 v1 자원이다. `financial-*` Lambda·ECR·역할(`Amazon_EventBridge_Scheduler_LAMBDA_32d73e5b95` 포함)은 다른 프로젝트라 건드리지 않는다.

```powershell
$R = "us-east-1"

# v1 수집 Lambda (Snowflake 비밀번호가 든 환경 변수) + 로그 그룹
aws lambda delete-function --region $R --function-name gh-archive-ingestion
aws logs delete-log-group --region $R --log-group-name /aws/lambda/gh-archive-ingestion

# v1 Lambda 컨테이너 이미지 저장소 (이미지째 삭제)
aws ecr delete-repository --region $R --repository-name gh-archive-ingestion --force

# v1 Lambda 실행 역할: 인라인 정책 → 관리형 정책 떼기 → 역할 → 콘솔이 만든 관리형 정책
aws iam delete-role-policy --role-name gh-archive-ingestion-role-tqnwcdv0 --policy-name gh-archive-s3-write
$ACCT = aws sts get-caller-identity --query Account --output text
$P1 = "arn:aws:iam::${ACCT}:policy/service-role/AWSLambdaBasicExecutionRole-0456cf3a-d2a3-430c-aaa8-2806b3d824d0"
aws iam detach-role-policy --role-name gh-archive-ingestion-role-tqnwcdv0 --policy-arn $P1
aws iam delete-role --role-name gh-archive-ingestion-role-tqnwcdv0
aws iam delete-policy --policy-arn $P1

# v1 일정용 역할 (콘솔이 만든 것. 지금 일정은 gh-archive-ingest-scheduler를 쓴다)
$P2 = "arn:aws:iam::${ACCT}:policy/service-role/Amazon-EventBridge-Scheduler-Execution-Policy-6709bc25-143c-4c33-98ab-5d25115845f5"
aws iam detach-role-policy --role-name Amazon_EventBridge_Scheduler_LAMBDA_4f7eed0a38 --policy-arn $P2
aws iam delete-role --role-name Amazon_EventBridge_Scheduler_LAMBDA_4f7eed0a38
aws iam delete-policy --policy-arn $P2

# Snowflake가 S3를 읽던 연동 역할 (Snowflake 계정을 신뢰 + AmazonS3FullAccess)
aws iam detach-role-policy --role-name gh-archive-snowflake-role --policy-arn arn:aws:iam::aws:policy/AmazonS3FullAccess
aws iam delete-role --role-name gh-archive-snowflake-role

# 지난 시험 워크플로 로그 그룹 (ADR-003 스파이크, PR 5 네트워크 확인)
aws logs delete-log-group --region $R --log-group-name "/aws/mwaa-serverless/gh-archive-network-check-iA4XTqV2mT/"
aws logs delete-log-group --region $R --log-group-name "/aws/mwaa-serverless/gh-archive-spike-dbt-bQou5YJoaW/"
aws logs delete-log-group --region $R --log-group-name "/aws/mwaa-serverless/gh-archive-spike-dbt-vpc-LZs7A456Ds/"
```

확인 (모두 빈 결과면 끝):

```powershell
aws lambda list-functions --region $R --query "Functions[?FunctionName=='gh-archive-ingestion'].FunctionName"
aws ecr describe-repositories --region $R --query "repositories[?repositoryName=='gh-archive-ingestion'].repositoryName"
aws iam list-roles --query "Roles[?contains(RoleName,'snowflake') || RoleName=='gh-archive-ingestion-role-tqnwcdv0' || RoleName=='Amazon_EventBridge_Scheduler_LAMBDA_4f7eed0a38'].RoleName"
```

## 3. 그 밖

- v1 Streamlit 앱 `gh-archive-dbt-jimin.streamlit.app`: share.streamlit.io에서 ⋮ → Delete. 새 앱은 `gh-archive-lakehouse.streamlit.app`.
- v1 저장소 `gh-archive-dbt` README에 보관 날짜와 새 저장소 링크를 적는다 (ADR-019. 사람이 직접 한다).
- 이 저장소에서 `git rm -r airflow` (v1 Airflow DAG·docker-compose).
