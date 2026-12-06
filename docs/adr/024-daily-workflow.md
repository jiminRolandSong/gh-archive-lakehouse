# ADR-024: 매일 작업 워크플로 (MWAA Serverless): 작업 구성, 배포, 알림

한국어 · [English](024-daily-workflow.en.md)

- 상태: 승인 (2026-11-29)
- 관련: ADR-003 (MWAA Serverless, 사설 VPC + NAT), ADR-007 (컴팩션·스냅샷), ADR-022 (증분), ADR-023 (gold 90일)
- 구현: phase 3 PR 6 (`orchestration/mwaa/`, `infra/terraform/main/pipeline_workflow.tf`)

## 결정 1: 작업 = `dbt_build` → `maintain_tables` (OPTIMIZE 없음)

| 작업 | 하는 일 |
|---|---|
| `dbt_build` | `dbt build --vars {start_day, end_day}`. raw → bronze → silver는 그날만 지우고 다시 넣고(ADR-022), gold 마트 4개는 90일로 다시 만들고(ADR-023), 테스트 23개 |
| `maintain_tables` | bronze_events, silver_events, silver_pr_labels에 `vacuum_max_snapshot_age_seconds = 604800`(7일)을 걸고 `VACUUM` |

인사이트(Claude API)는 PR 7에서 세 번째 작업 `generate_insights`로 붙였다 (ADR-025).

### OPTIMIZE를 뺀 근거 (ADR-007 §3의 "실제 파일 수를 본 뒤 필요 없으면 뺀다")
2026-11-29 Athena `$partitions`로 센 파일 수:

| 테이블 | 날짜 파티션 | 파티션당 데이터 파일 | 평균 크기 |
|---|---|---|---|
| bronze_events | 32 | 모두 1개 | 430MB |
| silver_events | 32 | 모두 1개 | 114MB |
| silver_pr_labels | 32 | 모두 1개 | 0.1MB |

하루를 한 번의 append로 쓰기 때문에 파티션마다 처음부터 파일이 1개다. OPTIMIZE(BIN_PACK)가 합칠 것이 없다.
같은 날을 다시 돌려도 DELETE가 파티션을 통째로 지우므로 파일이 늘지 않는다 (07-22 재실행 후에도 1개, 삭제 파일 0).
silver_pr_labels의 하루 파일(0.1MB)은 작지만 파티션마다 1개라 날짜를 넘어 합칠 수 없고, 읽을 때도 날짜 조건으로 파일 1개만 읽는다.
→ **OPTIMIZE는 넣지 않는다.** 파일 수가 늘어나는 변화(예: 시간 단위 증분)가 생기면 다시 본다.

### gold를 VACUUM하지 않는 이유
gold 마트는 dbt `table`이라 매일 새 위치(`schema_table_unique`)에 새 테이블을 만들고 옛 테이블과 파일을 지운다.
스냅샷이 쌓이지 않는다 (2026-11-29 확인: 여러 번 다시 만든 뒤에도 마트마다 S3 위치 1개).

## 결정 2: 처리 날짜 = 실행 예정일의 전날, 날짜는 작업이 dbt에 직접 넘긴다
- 일정: 매일 03:30 UTC (`daily.yaml`). 수집 Lambda는 매시 15분에 직전 시간 파일을 받으므로, 다음 날 0~2시 파일(late_hours) 중 마지막 2시 파일이 03:15에 실린다. 그 15분 뒤에 돈다.
- 날짜 = `dag_run.run_after`(예약 실행이면 예정 시각)의 전날. 재시도는 같은 실행이라 같은 날을 다시 처리한다.
  dbt 기본값(`run_started_at`의 전날)에 맡기지 않는다: 자정을 넘긴 재시도가 다른 날을 처리할 수 있다.
- 손으로 다른 날을 돌릴 때: 실행 매개변수 `START_DAY`/`END_DAY` (`start-workflow-run --override-parameters`). `daily.yaml`에 빈 기본값으로 선언한 Airflow params를 덮어쓴다.
  API 문서는 "환경 변수로 넘긴다"고 하지만 첫 시험(2026-11-29)에서 환경 변수에도 `dag_run.conf`에도 없었다(실행 기록에는 남음). 그래서 params 선언을 추가하고 params → conf → 환경 변수 순서로 찾는다.
  한 번에 31일까지 (작업 제한 시간 1시간). 그보다 긴 백필은 노트북에서 dbt를 직접 돌린다.
- 재시도: 기본값(1회, 5분 뒤). 두 작업 모두 다시 돌려도 결과가 같다 (DELETE + append, VACUUM).

## 결정 3: 배포 = Terraform이 CloudFormation 스택으로 워크플로를 만든다
- hashicorp/aws provider에 MWAA Serverless 리소스가 없다. `AWS::MWAAServerless::Workflow`(CloudFormation)를 `aws_cloudformation_stack` 하나로 만든다.
- 정의 YAML: 저장소 파일을 Terraform `aws_s3_object`가 올린다. 버전 ID를 스택에 넘기므로 YAML이 바뀌면 워크플로가 바뀐다.
  etag가 파일 md5라 `.gitattributes`로 LF를 고정한다 (Windows CRLF면 plan에 매번 변경이 나온다).
- 코드 zip: 사람이 `build_bundle.py`로 만들어 올린다. Terraform은 data 소스로 **지금 최신 버전 ID**를 읽어 스택에 넘긴다.
  zip만 다시 올리고 apply하면 워크플로가 새 코드로 바뀐다 (스파이크: S3 업로드만으로는 반영되지 않고 update가 필요하다).
  CI에서 zip을 만들지 않는 이유: CI는 읽기 전용 역할이고(ADR-020), 28MB 빌드를 PR마다 할 이유가 없다.
- 환경 변수 `LAKE_BUCKET`을 워크플로에 넣는다. dbt profile이 버킷 이름(계정 ID 포함)을 이것으로 받는다.
- YAML에 `start_date`를 쓰지 않는다. MWAA Serverless는 생성·수정 때 "미래 날짜"만 받아서, 넣으면 다음 update부터 실패한다.

### 검토한 선택지
| 안 | 탈락 이유 |
|---|---|
| `awscc` provider (`awscc_mwaaserverless_workflow`) | provider가 하나 늘고, 같은 Cloud Control 스키마라 얻는 것이 없다 |
| CLI 스크립트 (`create-workflow`/`update-workflow`) | 상태가 Terraform 밖에 남아 plan으로 차이를 볼 수 없다 |
| CI가 zip을 빌드·업로드 | CI에 쓰기 권한이 필요해진다 |

## 결정 4: 알림 = 실패 이벤트 메일 + "26시간 성공 없음" 알람, 대시보드 1개
- MWAA Serverless는 실행 상태를 EventBridge로 보낸다 (`aws.airflow-serverless`).
  - `Workflow Run Failed`, `Workflow Run Timeout` → SNS `gh-archive-ingest-alerts`(수집 실패와 같은 주제) → 메일.
  - `Workflow Run Succeeded` → 로그 그룹 `/aws/events/gh-archive-daily-runs`(90일).
  - 계정에 예약 워크플로가 이것 하나라 워크플로 ARN으로 거르지 않는다. 늘어나면 거른다.
- 실패 이벤트가 오지 않는 경우(일정이 꺼짐, 워크플로가 정의 오류로 시작도 못 함)를 잡으려고, 성공 규칙의 실행 횟수(`AWS/Events TriggeredRules`)가 26시간 동안 0이면 알람 → 메일.
  첫 성공 전에는 알람 상태이므로 apply 직후 손으로 한 번 실행한다.
- SNS 주제 정책을 새로 쓰면서 기본 정책(계정 소유자 접근, CloudWatch 알람 경로)을 그대로 넣고 EventBridge 발행 허용을 더했다.
- 대시보드 `gh-archive`: 알람 4개 상태, 매일 작업 성공·실패(일별), 수집 Lambda 실행·오류(시간별), Athena 스캔량(일별), NAT CPU·상태 점검, 매일 작업 결과 로그(`PIPELINE_*RESULT`).
- ADR-003 "3단계에서 확인할 것" 2번(실패 알림)은 첫 실패 메일을 받으면 닫는다.

## 감수하는 것
- 코드 zip 업로드는 사람 손이다. 업로드를 잊고 apply하면 옛 코드로 돈다 (plan에 VersionId 변경이 없는 것으로 알 수 있다).
- 성공 이벤트 하나에 의존하는 알람이라, EventBridge 이벤트 이름이 바뀌면 거짓 알람이 난다 (알람이 울리므로 조용히 놓치지는 않는다).
