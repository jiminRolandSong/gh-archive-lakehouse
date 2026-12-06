# 5단계 레이아웃 실험 결과

> 자동 생성 (`bench/report/layout_report.py`, 2026-12-06 08:10 UTC, git `b0eba00`, until 20261206T061858Z). 손으로 고치지 않는다.

- 정식 측정(EC2)만, (엔진, 레이아웃, 규모)마다 가장 최근 실행. 대표값 = 중앙값.
- 판정: 두 중앙값 차이가 재현성 임계값(DuckDB 5% 또는 0.05초, Athena 15% 또는 0.5초) 안이면 **차이 없음** (ADR-030).
- 표시: **무효** = 정합성 판정 mismatch·unstable, **불안정** = 재현성 판정 실패. 표시된 칸으로는 결론을 내지 않는다.
- 예외: **방향 확정** = 불안정 칸이지만 모든 회차에서 비율이 1.3배 이상(또는 1/1.3 이하)으로 같은 쪽. 어느 쪽이 빠른지만 결론으로 쓰고, 크기는 회차별 범위로만 적는다 (ADR-032).

사용한 실행: athena/silver_day/M `20261206T040710Z`, athena/silver_day/S `20261206T040231Z`, athena/silver_nopart/M `20261206T041258Z`, athena/silver_nopart/S `20261206T040641Z`, duckdb/bronze_day/M `20261206T040038Z`, duckdb/bronze_day/S `20261206T035502Z`, duckdb/silver_day/M `20261206T035523Z`, duckdb/silver_day/S `20261206T035222Z`, duckdb/silver_hourly/M `20261206T035859Z`, duckdb/silver_hourly/S `20261206T035424Z`, duckdb/silver_nopart/M `20261206T035839Z`, duckdb/silver_nopart/S `20261206T035410Z`, postgres/silver_day/M `20261206T051918Z`

## E1: 파티션 있음 vs 없음 (Q5 특정 하루)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 0.613 (0.602~0.622) | 0.604 (0.599~0.610) | 0.99× | 차이 없음 | 불안정 |  |
| duckdb | S | warm | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 0.432 (0.430~0.442) | 0.438 (0.434~0.485) | 1.01× | 차이 없음 | 불안정 |  |
| duckdb | M | cold | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 0.608 (0.607~0.637) | 1.964 (1.433~2.000) | 3.23× | 변형이 느림 | 불안정, 방향 확정 3.11~3.31× |  |
| duckdb | M | warm | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 0.436 (0.430~0.438) | 0.614 (0.573~0.628) | 1.41× | 변형이 느림 | 불안정 |  |
| athena | S | cold | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 2.584 (1.912~3.647) | 2.813 (2.575~3.271) | 1.09× | 차이 없음 | 불안정 | 26.6 → 33.0 |
| athena | S | warm | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 2.354 (1.905~3.020) | 2.158 (1.942~2.829) | 0.92× | 차이 없음 | 불안정 | 26.6 → 33.0 |
| athena | M | cold | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 2.162 (1.897~3.199) | 2.377 (1.947~3.416) | 1.10× | 차이 없음 |  | 26.6 → 262.6 |
| athena | M | warm | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 2.805 (1.937~3.689) | 2.574 (2.140~3.032) | 0.92× | 차이 없음 | 불안정 | 26.6 → 262.6 |

![E1](phase5_E1.png)

## E2: 파티션당 파일 1개 vs 1시간마다 쓴 작은 파일 (Q1~Q3)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day` q1_trending_repos | `silver_hourly` q1_trending_repos | 0.985 (0.977~0.991) | 0.568 (0.559~0.578) | 0.58× | 변형이 빠름 | 불안정, 방향 확정 0.58~0.58× |  |
| duckdb | S | warm | `silver_day` q1_trending_repos | `silver_hourly` q1_trending_repos | 0.794 (0.787~0.839) | 0.462 (0.460~0.466) | 0.58× | 변형이 빠름 | 불안정, 방향 확정 0.58~0.59× |  |
| duckdb | S | cold | `silver_day` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 0.444 (0.443~0.451) | 0.259 (0.257~0.259) | 0.58× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 0.298 (0.296~0.299) | 0.165 (0.164~0.166) | 0.55× | 변형이 빠름 |  |  |
| duckdb | S | cold | `silver_day` q3_language_trends | `silver_hourly` q3_language_trends | 1.200 (1.187~1.210) | 0.467 (0.465~0.474) | 0.39× | 변형이 빠름 | 불안정, 방향 확정 0.39~0.40× |  |
| duckdb | S | warm | `silver_day` q3_language_trends | `silver_hourly` q3_language_trends | 0.919 (0.917~0.928) | 0.367 (0.364~0.372) | 0.40× | 변형이 빠름 | 불안정, 방향 확정 0.39~0.40× |  |
| duckdb | M | cold | `silver_day` q1_trending_repos | `silver_hourly` q1_trending_repos | 3.337 (3.299~3.387) | 3.353 (3.288~3.367) | 1.00× | 차이 없음 | 불안정 |  |
| duckdb | M | warm | `silver_day` q1_trending_repos | `silver_hourly` q1_trending_repos | 3.050 (3.038~3.182) | 2.969 (2.962~2.977) | 0.97× | 차이 없음 | 불안정 |  |
| duckdb | M | cold | `silver_day` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 1.235 (1.213~1.429) | 1.268 (1.220~1.278) | 1.03× | 차이 없음 | 불안정 |  |
| duckdb | M | warm | `silver_day` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 1.072 (1.039~1.077) | 1.008 (1.007~1.011) | 0.94× | 변형이 빠름 | 불안정 |  |
| duckdb | M | cold | `silver_day` q3_language_trends | `silver_hourly` q3_language_trends | 3.080 (3.033~3.534) | 2.576 (2.547~2.604) | 0.84× | 변형이 빠름 | 불안정 |  |
| duckdb | M | warm | `silver_day` q3_language_trends | `silver_hourly` q3_language_trends | 2.760 (2.746~2.774) | 2.229 (2.216~2.232) | 0.81× | 변형이 빠름 | 불안정 |  |

![E2](phase5_E2.png)

## E4: 모든 칸 vs 두 칸 (Q7a vs Q7b, 같은 테이블)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 1.143 (1.138~1.148) | 0.123 (0.123~0.124) | 0.11× | 변형이 빠름 | 불안정, 방향 확정 0.11~0.11× |  |
| duckdb | S | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 0.667 (0.664~0.716) | 0.057 (0.057~0.072) | 0.09× | 변형이 빠름 | 불안정, 방향 확정 0.09~0.09× |  |
| duckdb | M | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 5.558 (5.429~5.582) | 0.697 (0.235~0.726) | 0.13× | 변형이 빠름 | 불안정, 방향 확정 0.05~0.13× |  |
| duckdb | M | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 1.920 (1.906~1.923) | 0.174 (0.173~0.175) | 0.09× | 변형이 빠름 | 불안정, 방향 확정 0.09~0.09× |  |
| athena | S | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 4.770 (4.102~5.426) | 1.498 (1.290~1.708) | 0.31× | 변형이 빠름 |  | 116.6 → 13.9 |
| athena | S | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 4.111 (3.872~5.829) | 1.701 (1.479~3.659) | 0.41× | 변형이 빠름 |  | 116.6 → 13.9 |
| athena | M | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 9.556 (8.908~10.002) | 1.697 (1.481~2.596) | 0.18× | 변형이 빠름 |  | 794.9 → 96.3 |
| athena | M | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 8.726 (8.229~10.424) | 1.724 (1.491~2.351) | 0.20× | 변형이 빠름 | 불안정, 방향 확정 0.20~0.31× | 794.9 → 96.3 |

![E4](phase5_E4.png)

## E5: silver 타입 칸 vs bronze JSON 파싱 (Q4 라벨)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day` q4_label_usage | `bronze_day` q4_label_usage | 0.058 (0.057~0.059) | 2.590 (1.975~2.619) | 44.66× | 변형이 느림 |  |  |
| duckdb | S | warm | `silver_day` q4_label_usage | `bronze_day` q4_label_usage | 0.006 (0.005~0.006) | 0.463 (0.447~0.464) | 77.17× | 변형이 느림 | 불안정, 방향 확정 74.33~86.17× |  |
| duckdb | M | cold | `silver_day` q4_label_usage | `bronze_day` q4_label_usage | 0.064 (0.038~0.064) | 17.903 (17.475~17.921) | 279.73× | 변형이 느림 |  |  |
| duckdb | M | warm | `silver_day` q4_label_usage | `bronze_day` q4_label_usage | 0.010 (0.010~0.010) | 2.761 (2.750~2.771) | 276.10× | 변형이 느림 | 불안정, 방향 확정 276.10~285.09× |  |

![E5](phase5_E5.png)

## 근거: 파일·행 그룹 구조 (`files_*`)

| 레이아웃 | 규모 | 테이블 | 파일 | 행 그룹 | 바이트 | 행 그룹당 행 수 (최소~최대) |
|---|---|---|---|---|---|---|
| `bronze_day` | M | bronze_events | 7 | 28 | 3,033,526,128 | 271,308~1,232,896 |
| `bronze_day` | S | bronze_events | 1 | 4 | 434,134,123 | 365,658~1,193,984 |
| `silver_day` | M | silver_events | 7 | 7 | 794,883,518 | 3,881,678~4,064,217 |
| `silver_day` | M | silver_pr_labels | 7 | 7 | 693,021 | 3,039~5,431 |
| `silver_day` | S | silver_events | 1 | 1 | 116,619,841 | 3,927,554~3,927,554 |
| `silver_day` | S | silver_pr_labels | 1 | 1 | 104,621 | 4,542~4,542 |
| `silver_hourly` | M | silver_events | 168 | 168 | 579,048,508 | 139,191~174,171 |
| `silver_hourly` | S | silver_events | 24 | 24 | 84,046,524 | 149,589~173,986 |
| `silver_nopart` | M | silver_events | 4 | 8 | 873,173,654 | 2,343,700~4,256,099 |
| `silver_nopart` | S | silver_events | 1 | 1 | 116,659,350 | 3,927,554~3,927,554 |

## 근거: DuckDB 쿼리 프로파일 (`explain_duckdb_*`)

| 레이아웃 | 규모 | 쿼리 | 스캔 연산자 | 읽은 파일 | 스캔이 내보낸 행 |
|---|---|---|---|---|---|
| `bronze_day` | M | q4_label_usage | 1 | 7 | 42,031 |
| `bronze_day` | S | q4_label_usage | 1 | 1 | 6,545 |
| `silver_day` | M | q1_trending_repos | 1 | 7 | 27,849,189 |
| `silver_day` | M | q2_contributor_retention | 1 | 7 | 27,849,189 |
| `silver_day` | M | q3_language_trends | 1 | 7 | 27,849,189 |
| `silver_day` | M | q4_label_usage | 1 | 7 | 29,638 |
| `silver_day` | M | q5_one_day | 1 | 1 | 3,927,554 |
| `silver_day` | M | q6_one_repo | 1 | 7 | 41,581 |
| `silver_day` | M | q7a_all_columns | 1 | 7 | 27,849,189 |
| `silver_day` | M | q7b_two_columns | 1 | 7 | 27,849,189 |
| `silver_day` | S | q1_trending_repos | 1 | 1 | 3,927,554 |
| `silver_day` | S | q2_contributor_retention | 1 | 1 | 3,927,554 |
| `silver_day` | S | q3_language_trends | 1 | 1 | 3,927,554 |
| `silver_day` | S | q4_label_usage | 1 | 1 | 4,542 |
| `silver_day` | S | q5_one_day | 1 | 1 | 3,927,554 |
| `silver_day` | S | q6_one_repo | 1 | 1 | 5,572 |
| `silver_day` | S | q7a_all_columns | 1 | 1 | 3,927,554 |
| `silver_day` | S | q7b_two_columns | 1 | 1 | 3,927,554 |
| `silver_hourly` | M | q1_trending_repos | 1 | 168 | 27,849,189 |
| `silver_hourly` | M | q2_contributor_retention | 1 | 168 | 27,849,189 |
| `silver_hourly` | M | q3_language_trends | 1 | 168 | 27,849,189 |
| `silver_hourly` | S | q1_trending_repos | 1 | 24 | 3,927,554 |
| `silver_hourly` | S | q2_contributor_retention | 1 | 24 | 3,927,554 |
| `silver_hourly` | S | q3_language_trends | 1 | 24 | 3,927,554 |
| `silver_nopart` | M | q5_one_day | 1 | 4 | 3,927,554 |
| `silver_nopart` | S | q5_one_day | 1 | 1 | 3,927,554 |
