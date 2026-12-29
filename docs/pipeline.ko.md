# 파이프라인

한국어 · [English](pipeline.md)

벤치마크가 측정하는 데이터를 매일 만드는 파이프라인입니다. 노트북 없이 AWS에서 돕니다.
각 부분이 왜 이렇게 생겼는지는 아래에 링크한 ADR에 있습니다.

## 흐름

| 단계 | 하는 일 | 일정 | ADR |
|---|---|---|---|
| 수집 | EventBridge가 Lambda를 깨우고, Lambda는 직전 시간의 GH Archive 파일을 받아 `s3://<raw>/year=/month=/day=/hour=/`에 올린다. 업로드만 하고 변환하지 않는다 | 매시 15분 | [002](adr/002-ingestion-eventbridge.md) |
| bronze | `bronze_events` (Iceberg). 공통 칸 + `payload`는 JSON 문자열 그대로. 다시 내려받지 않고 silver를 다시 만들 수 있다 | 매일 | [004](adr/004-schema-bronze-silver.md) |
| silver | `silver_events`(벤치마크 쿼리가 쓰는 칸만, `event_id`는 문자열)와 `silver_pr_labels`(라벨 1개 = 1행). `day(created_at)` 파티션 | 매일 | [006](adr/006-silver-schema-and-partition.md) |
| gold | 마트 4개(인기 저장소, 기여자 잔존, 활동 추세(이벤트 카테고리별), 라벨 사용)를 최근 90일만 다시 계산 | 매일 | [023](adr/023-gold-window.md) |
| 내보내기 | gold 마트를 JSON으로 `s3://<lake>/exports/gold/`에 쓴다 | 매일 | [026](adr/026-streamlit-reads-exports.md) |
| 인사이트 | gold 마트를 Claude API에 보내고, 요약을 `exports/insights/latest.json`에 쓴다 | 매일 | [025](adr/025-daily-insights.md) |
| 대시보드 | Streamlit은 내보낸 파일만 읽는다 | 볼 때 | [026](adr/026-streamlit-reads-exports.md) |

카탈로그는 AWS Glue, 쓰기 엔진은 dbt-athena를 통한 Athena ([ADR-001](adr/001-write-engine-athena.md)).

## 증분 적재

dbt는 날짜 범위(`start_day`, `end_day`, 기본 어제)를 처리합니다. pre-hook이 그 범위를 지우고 모델이 다시 append하므로,
같은 날을 다시 돌려도 결과가 같습니다. 다음 날 00~02시 파일도 함께 읽고 `created_at`으로 거르는데,
파일의 시간과 이벤트의 `created_at`이 어긋날 수 있어서(같은 이벤트가 이웃한 두 시간 파일에 들어 있기도 함) 날짜를 파일 경로가 아니라 `created_at`으로 정하기 때문입니다.
bronze와 silver는 `--full-refresh`를 무시합니다 ([ADR-022](adr/022-dbt-athena-incremental.md)).

## 매일 작업

MWAA Serverless 워크플로 `gh-archive-daily`, 03:30 UTC ([`orchestration/mwaa/daily.yaml`](../orchestration/mwaa/daily.yaml), [ADR-024](adr/024-daily-workflow.md)):

```
dbt_build ──┬─ maintain_tables    VACUUM, 스냅샷 7일 보관
            ├─ export_gold        Streamlit용 gold JSON
            └─ generate_insights  Claude API 요약
```

- 03:30은 다음 날 02시 파일이 수집된 지 15분 뒤입니다.
- OPTIMIZE 단계는 없습니다: 하루를 append 한 번으로 쓰므로 파티션마다 처음부터 파일이 1개입니다 ([ADR-024](adr/024-daily-workflow.md)).
  나중에 벤치마크에서 이 결정의 부작용이 드러났습니다: 그 파일 하나에 행 그룹도 1개입니다 (레이아웃 실험 E2, [결과](phase5-layout-results.md)).
- 작업은 사설 VPC에서 돕니다. NAT 인스턴스 1대로 Athena·Glue·Claude API에 나가고, S3는 무료 게이트웨이 엔드포인트로 갑니다 ([ADR-003](adr/003-transform-orchestration-mwaa-serverless.md)).
- 실행이 실패하거나 26시간 동안 성공한 실행이 없으면 SNS 메일이 옵니다. 수집도 재시도까지 실패하거나 3시간 동안 한 번도 실행되지 않으면 메일이 옵니다 ([ADR-002](adr/002-ingestion-eventbridge.md)). CloudWatch 대시보드: `gh-archive`.
- 코드 묶음: `orchestration/mwaa/build_bundle.py`로 만들어 손으로 올립니다. 배포 절차: [`orchestration/mwaa/README.md`](../orchestration/mwaa/README.md).
- 런북: [매일 작업이 실패했을 때](runbooks/daily-job-failure.md) (2026-12-06 인사이트 실패 사례 포함), [수집이 실패해 시간 파일이 빠졌을 때](runbooks/ingest-failure.md), [잘못 쓴 데이터를 Iceberg 스냅샷으로 되돌리기](runbooks/iceberg-restore.md).

## 인프라

AWS 리소스는 모두 Terraform으로 관리합니다 ([`infra/terraform/`](../infra/terraform/), [ADR-020](adr/020-phase2-terraform-baseline.md)):
S3 state와 네이티브 잠금, raw·lake 버킷, Glue 데이터베이스, 쿼리당 스캔 상한이 있는 Athena workgroup, AWS Budgets 알림,
수집 Lambda와 일정, 매일 작업 네트워크와 역할, 측정용 EC2(`create_bench_ec2=true`일 때만 생성).
CI는 GitHub OIDC로 lint·테스트·`terraform plan`을 돌리고, 저장해 둔 AWS 키는 없습니다.

## Streamlit 대시보드

`streamlit_app.py`는 매일 작업이 S3 `exports/`에 쓴 JSON 파일만 읽습니다 ([ADR-026](adr/026-streamlit-reads-exports.md)). Benchmark 탭만 이 저장소의 결과 파일을 읽습니다 ([ADR-035](adr/035-benchmark-tab.md)).

Streamlit Community Cloud 배포 (처음 한 번):
1. 읽기 전용 키 만들기: `aws iam create-access-key --user-name gh-archive-streamlit` (Terraform `streamlit.tf`가 사용자를 만들고, 이 사용자는 `exports/*`만 읽을 수 있다)
2. share.streamlit.io → Create app → 이 저장소, 브랜치 `main`, 파일 `streamlit_app.py`
3. Advanced settings → Secrets:
   ```toml
   [aws]
   access_key_id = "..."
   secret_access_key = "..."
   bucket = "gh-archive-lake-<계정 ID>"
   ```

노트북에서: `$env:LAKE_BUCKET = terraform "-chdir=infra/terraform/main" output -raw lake_bucket` 후 `streamlit run streamlit_app.py` (AWS CLI 기본 자격 증명 사용).

## Snowflake (제거함)

이전 버전은 같은 데이터를 Snowflake에 적재했습니다. 제거하기 전에 Snowflake 네이티브 테이블에서 Q1~Q4를 한 번 재서
"옮기기 전" 기준값으로 남겼습니다 ([ADR-008](adr/008-engine-scope.md)). Snowflake는 2026-11-29에 제거했고 ([ADR-027](adr/027-remove-snowflake.md)),
기준값 측정 코드와 결과는 보관용으로 `bench/`에 남아 있으며 다시 실행할 수 없습니다.
