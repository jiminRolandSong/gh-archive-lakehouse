# ADR-008: 비교 엔진 범위 = DuckDB + Athena + PostgreSQL

한국어 · [English](008-engine-scope.en.md)

- 상태: 승인 (2026-11-16)
- 해결한 질문: Q5-1, Q5-2, Q5-3

## 결정
| 엔진 | 역할 | 실행 위치 | 비용 |
|---|---|---|---|
| DuckDB | 레이아웃 실험 주력, 단일 노드 임베디드 엔진 | 노트북 | 0 |
| Athena | 파이프라인 쓰기 엔진, 서버리스 분산 엔진 | AWS | 스캔 $5/TB |
| PostgreSQL | **행 저장소 기준선**. 같은 데이터를 PG 일반(힙) 테이블에 적재해서 비교 | 노트북 (docker) | 0 |

- PostgreSQL은 pg_lake로 Iceberg를 읽는 방식이 아니라 **네이티브 테이블에 적재**하는 방식이다. pg_lake는 실행을 DuckDB 기반 서버에 넘기므로 측정 결과가 사실상 DuckDB가 된다.

## 제외
- **Trino**: Athena가 Trino 기반이라 비교에서 얻는 이야기가 겹친다.
- **Snowflake**: 기존 파이프라인 엔진이라 "옮기기 전과 후" 비교 가치는 있다. 그러나 외부 Iceberg 연결 설정(catalog integration, external volume, IAM), 크레딧 비용, 60초 최소 과금 관리가 범위 대비 부담이 커서 제외한다. 파이프라인과 벤치마크 모두에서 Snowflake를 완전히 뺀다.

## 결과
- Snowflake 관련 코드(`analyses/snowlake_setup/`, Lambda의 `copy_into_snowflake`, DAG의 Snowflake profile, dbt-snowflake 의존성)는 마이그레이션 단계에서 제거한다.
- 벤치마크 스크립트는 엔진별 파일로 나누므로, 나중에 엔진을 추가해도 기존 코드를 고치지 않는다.
