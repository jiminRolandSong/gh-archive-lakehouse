# ADR-001: 쓰기 엔진 = Athena, 카탈로그 = Glue, 컴팩션 = Athena OPTIMIZE

한국어 · [English](001-write-engine-athena.en.md)

- 상태: 승인 (2026-11-16)
- 해결한 질문: Q1-3 / Q2-6 (쓰기 엔진), Q2-4 (카탈로그), Q2-7 (컴팩션·스냅샷 만료 엔진)

## 결정
- dbt가 Iceberg 테이블을 쓸 때는 **dbt-athena**를 사용한다.
- 카탈로그는 **AWS Glue Data Catalog**를 사용한다.
- 컴팩션은 Athena `OPTIMIZE ... REWRITE DATA USING BIN_PACK`, 스냅샷 정리는 Athena `VACUUM`으로 실행한다.
- "로컬 우선" 원칙은 **실험 쪽에 적용**한다. 레이아웃 실험의 주력 엔진은 DuckDB로 하고, 로컬 사본을 대상으로 무료로 반복한다.

## 검토한 선택지
| 선택지 | 장점 | 탈락 이유 |
|---|---|---|
| Trino (로컬 docker) | 로컬·무료, Iceberg 지원이 성숙함, 컴팩션 가능 | JVM 설정과 메모리 부담. 리뷰할 때 설명할 설정이 늘어남 |
| DuckDB | 가장 가볍고 단순함 | 쓰기에 REST 카탈로그가 필요하고, dbt 연동이 dbt v2 전용이며, 파티션 테이블의 DELETE/UPDATE 제약(2025년 말 기준)이 있음. 컴팩션 지원도 미확인. Iceberg를 처음 배우는 단계에서 불확실성이 너무 많음 |
| Athena | dbt-athena의 Iceberg 지원이 가장 성숙함. 컴팩션·스냅샷 정리를 SQL로 처리. Glue로 카탈로그 결정까지 해결 | 채택 |

## 근거
1. Iceberg를 처음 다루므로 동시에 배우는 기술의 수를 줄인다. 막혔을 때 원인을 분리하기 쉬워야 한다.
2. 비용은 무시할 수준이다. $5/TB 스캔에 쿼리당 최소 10MB가 과금된다. 하루치 증분은 회당 약 1센트이고, workgroup 스캔 상한과 Budgets 알림으로 실수를 막는다.
3. Glue는 Athena, Snowflake, DuckDB가 모두 읽을 수 있어 엔진 비교 구조와 맞는다.

## 대가
- 파이프라인 개발과 CI에 AWS 연결이 필요하다 (CI는 OIDC 사용).
- 로컬 개발 루프가 느리다. XS 규모(1시간치) 데이터로 개발해 완화한다.

## 다시 검토할 조건
- AWS 계정 없이 재현할 수 있는 것이 최우선 목표가 될 때
- DuckDB 최신 버전에서 위 제약이 해소된 것이 확인될 때. dbt 모델 SQL 대부분을 재사용할 수 있으므로 전환 비용은 낮다.
