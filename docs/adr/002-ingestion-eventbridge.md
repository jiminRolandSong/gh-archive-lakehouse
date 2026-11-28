# ADR-002: 수집 트리거 = EventBridge → Lambda (Airflow에서 분리)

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
