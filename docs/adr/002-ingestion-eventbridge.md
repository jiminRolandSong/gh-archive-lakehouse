# ADR-002: 수집 트리거 = EventBridge → Lambda (Airflow에서 분리)

한국어 · [English](002-ingestion-eventbridge.en.md)

- 상태: 승인 (2026-11-16)

## 배경
- 현재는 로컬 docker compose의 Airflow DAG(`gh_archive_pipeline`, 매시 5분)가 Lambda를 호출하고, Lambda가 S3 업로드와 Snowflake `COPY INTO`를 함께 실행한다.
- EventBridge 규칙은 이미 만들어져 있지만 꺼져 있다.
- 문제: 노트북이 꺼져 있으면 수집이 멈춰 데이터가 갱신되지 않는다.

## 결정
- 수집은 **EventBridge 스케줄 → Lambda → S3 raw**로 Airflow와 분리한다.
- Lambda에서 `copy_into_snowflake`를 제거해, Lambda는 "GH Archive 파일을 받아 S3에 올리기"만 담당한다.
- S3 경로 `raw/year=/month=/day=/hour=/`는 유지한다. Athena 외부 테이블이 이 경로를 그대로 읽는다.

## 근거
- 수집과 변환을 분리하면 변환이 멈춰도 raw 데이터는 끊기지 않는다. dbt 증분 모델이 밀린 구간을 따라잡는다.
- 이미 만들어 둔 리소스를 다시 켜는 것이라 추가 작업과 비용이 거의 없다. 하루 24회 호출이면 월 1달러 미만으로 예상한다.

## 후속 작업
- Lambda가 이미 올라간 시간대를 다시 처리해도 결과가 같아야 한다(멱등). 같은 S3 키에 덮어쓰므로 현재도 충족한다.
- 실패한 시간대 재처리: `backfill.py` 유지. 실패 알림(Lambda 오류 → CloudWatch 알람)은 Terraform 단계에서 추가한다.
- EventBridge 규칙과 Lambda를 Terraform으로 가져온다(import).
  - 개정 (2026-11-28, ADR-020): Lambda는 가져오지 않는다. 환경 변수의 비밀값이 state에 남기 때문이다. 3단계에서 S3 업로드만 하는 새 Lambda를 Terraform으로 만든다.

## 개정 (2026-11-28, 3단계 PR `phase3-pr2-lambda`)
- **새 Lambda `gh-archive-raw-ingest`를 Terraform으로 만든다.** v1 Lambda `gh-archive-ingestion`은 건드리지 않고, 3단계 7번(Snowflake 제거) 때 ECR 저장소·콘솔이 만든 일정 역할과 함께 지운다. 그때까지 부르는 곳이 없다.
- **패키징 = zip, 외부 패키지 없음.** urllib(표준 라이브러리)로 받고 boto3(Lambda 런타임에 포함)로 올린다. Terraform `archive_file`이 `ingestion/lambda_function.py`를 묶으므로 docker 빌드·ECR이 필요 없다. 탈락: 컨테이너 이미지 유지(빌드·푸시가 Terraform 밖 단계로 남음).
- **일정 = 매시 15분(UTC).** GH Archive가 시간 파일을 올리는 데 몇 분 걸린다. Lambda가 "직전 시간"을 UTC로 계산하므로 일정 시간대도 UTC로 맞췄다 (예전: 정각, America/New_York).
- **재시도:** 함수 실행 실패는 Lambda 비동기 재시도 2회(약 1분, 2분 뒤)가 맡고, 일정의 재시도 2회는 Lambda에 요청을 전달하지 못한 경우만 맡는다.
- **실패 알림:** 한 시간에 Lambda 오류가 3번(처음 + 재시도 2회 모두 실패)이면 CloudWatch 알람 → SNS → 이메일(Budgets와 같은 주소). 첫 시도만 실패한 경우는 알리지 않는다. 채우기는 `ingestion/backfill.py`.
- 실행 역할은 raw 버킷 `raw/` 아래 쓰기·조각 지우기·크기 확인(GetObject)과 로그 쓰기만 갖는다. 지우기 권한은 없다 (버전 관리가 없는 raw 버킷에 7월 벤치마크 원본이 있다).

## 개정 (2026-12-28)
- **수집 멈춤 알림을 추가한다.** Lambda 실행이 3시간 연속 0번이면 알람 `gh-archive-ingest-stopped` → 같은 SNS → 이메일. 다시 실행되면 한 번 더 메일이 온다. 일정이 꺼지거나 Lambda를 부르지 못하면 오류가 0번이라, 위 실패 알림으로는 알 수 없었다.
- **3시간인 이유:** Lambda는 매시 한 번 실행된다. 한 번 밀린 것으로는 울리지 않으면서, 다음 매일 작업 전에 채울 시간이 대부분 남는다. 2026-12-28 기준 최근 28일(672시간)에는 실행이 없던 시간이 없었다.
