# ADR-003: 변환 오케스트레이션 = MWAA Serverless (스파이크 통과 조건부)

- 상태: **제안. 스파이크 결과에 따라 승인 또는 대안으로 전환** (2026-11-16)
- 수정: ADR-015에 따라 dbt 실행 주기를 하루 1회로 변경, 대안을 GitHub Actions로 확정

## 배경
- dbt 변환(Athena 대상)을 노트북과 무관하게 정기적으로 실행해야 한다.
- 검토한 선택지: A 로컬 Airflow 유지 / B GitHub Actions 예약 실행 / C MWAA Serverless / D EC2에 docker compose 올리기 / Step Functions
- Airflow를 유지하면서 상시 운영하고 싶어서 C를 우선 검토한다.

## 실행 주기
- **하루 1회**: dbt build(증분) → OPTIMIZE(어제 파티션) → VACUUM(7일) → Claude 인사이트 (ADR-015)

## MWAA Serverless 특징 (2026-11 기준, 확인한 내용)
- 태스크 실행 시간에만 과금된다(태스크 1시간당 약 $0.08, 최소 1분). 환경을 상시 켜 두는 비용이 없다.
- 서울 리전에서 사용할 수 있다.
- 워크플로는 YAML(dag-factory 형식)로 정의한다. 기존 Python DAG를 다시 써야 한다.
- PythonOperator와 BashOperator는 2026-08-18에 추가됐다. 제약은 코드 250MB, 태스크 60분, 인터넷 접근 불가.

## 스파이크에서 확인할 것 (통과 기준)
1. dbt-core + dbt-athena + 의존성이 250MB 코드 한도 안에 들어가는가
2. 인터넷 없이 Athena, Glue, S3 API 호출이 되는가 (VPC 엔드포인트 등 필요 구성 포함)
3. `dbt deps` 없이 패키지(dbt_utils)를 함께 포함해서 실행되는가
4. 실패 시 재시도와 알림이 동작하는가
5. 월 비용 실측치가 예상 범위 안인가

(하루 1회로 바뀌면서 "60분 안에 끝나는가" 항목은 제거했다.)

## 스파이크 실패 시 대안
- **GitHub Actions 예약 실행** (무료, OIDC로 AWS 접근). Airflow는 로컬 개발·백필 용도로만 남긴다.
- Step Functions는 탈락: 자체적으로 dbt를 실행하지 못해 실행할 곳(ECS 또는 Lambda)이 하나 더 필요하다.

## 예상 비용
- 하루 1회, 태스크 4개, 각 1~5분 → 월 몇 태스크-시간 → **월 1달러 안팎**. 실측 후 갱신한다.
