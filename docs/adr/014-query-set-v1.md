# ADR-014: 벤치마크 쿼리 세트 v1 = 7개

한국어 · [English](014-query-set-v1.en.md)

- 상태: 승인 (2026-11-16). SQL 작성과 동결은 4단계에서 한다.
- **2026-11-22: Q4 정의를 ADR-016에 따라 변경** (라벨별 "라벨이 붙은 PR 수" 일별 Top 20).
- **2026-11-28: Q1·Q2·Q3를 ADR-021에 따라 변경** (Q1 순위 = 7일 이동 고유 기여자 합, Q2 = 첫 활동 날 코호트, Q3 = 전날 비교. Q2·Q3는 벤치마크 쿼리만 바꾸고 gold 마트는 그대로). 결과 칸 규칙(정수 칸만, ORDER BY 없음)도 ADR-021.
- **2026-11-29: v1 동결.** 엔진별 SQL(DuckDB·Athena·PostgreSQL 각 8파일 = Q1\~Q6 + Q7a·Q7b, ADR-029)과 Snowflake 기준값 SQL 4파일의 내용 해시를 `bench/queries/v1/FROZEN.json`에 남기고 `tests/test_queries_frozen.py`로 확인한다. 동결 전 확인: XS·S에서 세 엔진(PG 힙·인덱스 포함) 결과 해시 일치, M에서 Athena Q1\~Q4 결과 해시가 Snowflake 기준값(2026-11-28)과 일치.
- ADR-005(쿼리 출처)를 구체화한다.

## 결정
| # | 쿼리 | 출처 | 주로 쓰는 곳 |
|---|---|---|---|
| Q1 | trending_repos: 저장소별 일 집계 → 7일 이동합 → Top 100 (순위 = 고유 기여자, ADR-021) | mart_trending_repos | 엔진 비교, E2 |
| Q2 | contributor_retention: 첫 활동 날 코호트 → 0\~6일 뒤 잔존 (마트는 월 코호트, ADR-021) | mart_contributor_retention | 엔진 비교, E2 |
| Q3 | language_trends: 일별 카테고리 집계 → 전날 비교 (마트는 7일 전 비교, ADR-021) | mart_language_trends | 엔진 비교, E2 |
| Q4 | label_usage: PR 라벨별 `count(distinct repo_id, pr_number)` 일별 Top 20 (ADR-016) | mart_label_usage (3단계에서 새 정의로 수정) | 엔진 비교, E5 (bronze vs silver) |
| Q5 | 특정 하루 조회 | 확인용 | E1 (파티션 프루닝) |
| Q6 | 특정 저장소 하나 조회 | 확인용 | E3 (정렬, min/max 통계) |
| Q7 | `SELECT *` vs 필요한 칸만 | 확인용 | E4 (컬럼 저장) |

## 근거
- 실험(E1\~E5)마다 그 효과를 증명하는 쿼리가 최소 하나씩 있다.
- 확인용 쿼리를 4개에서 3개로 줄였다. 실험 범위가 정해지면서 4번째 후보가 맡을 실험이 없어졌기 때문이다.

## 규칙
- 마트 쿼리는 dbt 모델 로직을 옮기되, 벤치마크에서는 단일 SQL로 실행한다 (dbt를 거치지 않는다).
- 엔진별 문법 차이는 `bench/queries/v1/<engine>/`에 분리하고, 결과가 같음을 정합성 검사로 증명한다.
- 동결 후 수정하려면 v2를 만들고 새 ADR을 쓴다.
