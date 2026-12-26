# 5단계 레이아웃 실험 결과

> 자동 생성 (`bench/report/layout_report.py`, 2026-12-26 01:08 UTC, git `809cfd1`, since 20261225T140343Z). 손으로 고치지 않는다.

- 정식 측정(EC2)만, (엔진, 레이아웃, 규모)마다 가장 최근 실행. 대표값 = 중앙값.
- 판정: 두 중앙값 차이가 재현성 임계값(DuckDB 5% 또는 0.05초, Athena 15% 또는 0.5초) 안이면 **차이 없음** (ADR-030).
- 표시: **무효** = 정합성 판정 mismatch·unstable, **불안정** = 재현성 판정 실패. 표시된 칸으로는 결론을 내지 않는다.
- 예외: **방향 확정** = 불안정 칸이지만 모든 회차에서 비율이 1.3배 이상(또는 1/1.3 이하)으로 같은 쪽. 어느 쪽이 빠른지만 결론으로 쓰고, 크기는 회차별 범위로만 적는다 (ADR-032).

사용한 실행: athena/silver_day/L `20261225T213710Z`, athena/silver_day/M `20261225T213136Z`, athena/silver_day/S `20261225T212721Z`, athena/silver_nopart/M `20261225T213644Z`, athena/silver_nopart/S `20261225T213110Z`, duckdb/bronze_day/M `20261225T211244Z`, duckdb/bronze_day/S `20261225T210422Z`, duckdb/silver_day/L `20261225T211440Z`, duckdb/silver_day/M `20261225T210444Z`, duckdb/silver_day/S `20261225T210048Z`, duckdb/silver_day_rg24/M `20261225T211024Z`, duckdb/silver_day_rg24/S `20261225T210328Z`, duckdb/silver_day_sorted/M `20261225T211236Z`, duckdb/silver_day_sorted/S `20261225T210415Z`, duckdb/silver_hourly/M `20261225T210837Z`, duckdb/silver_hourly/S `20261225T210252Z`, duckdb/silver_nopart/M `20261225T210817Z`, duckdb/silver_nopart/S `20261225T210237Z`, postgres/silver_day/L `20261225T235022Z`, postgres/silver_day/M `20261225T221125Z`

## E1: 파티션 있음 vs 없음 (Q5 특정 하루)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 0.648 (0.634~0.671) | 0.670 (0.633~0.682) | 1.03× | 차이 없음 | 불안정 |  |
| duckdb | S | warm | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 0.494 (0.481~0.500) | 0.498 (0.487~0.504) | 1.01× | 차이 없음 |  |  |
| duckdb | M | cold | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 0.680 (0.665~0.681) | 1.762 (1.442~1.786) | 2.59× | 변형이 느림 |  |  |
| duckdb | M | warm | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 0.516 (0.510~0.536) | 0.680 (0.635~0.694) | 1.32× | 변형이 느림 |  |  |
| athena | S | cold | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 2.569 (1.920~2.780) | 2.177 (1.941~3.277) | 0.85× | 차이 없음 | 불안정 | 26.6 → 33.0 |
| athena | S | warm | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 1.914 (1.702~2.568) | 2.133 (1.908~3.023) | 1.11× | 차이 없음 | 불안정 | 26.6 → 33.0 |
| athena | M | cold | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 1.911 (1.679~2.376) | 2.142 (2.136~3.649) | 1.12× | 차이 없음 |  | 26.6 → 262.6 |
| athena | M | warm | `silver_day` q5_one_day | `silver_nopart` q5_one_day | 1.708 (1.686~2.146) | 1.916 (1.889~2.161) | 1.12× | 차이 없음 | 불안정 | 26.6 → 262.6 |

![E1](phase5_E1.png)

## E2: 파티션당 파일 1개 vs 1시간마다 쓴 작은 파일 (Q1~Q3)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day` q1_trending_repos | `silver_hourly` q1_trending_repos | 1.081 (1.032~1.117) | 0.590 (0.582~0.615) | 0.55× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day` q1_trending_repos | `silver_hourly` q1_trending_repos | 0.878 (0.867~0.910) | 0.511 (0.503~0.522) | 0.58× | 변형이 빠름 |  |  |
| duckdb | S | cold | `silver_day` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 0.453 (0.449~0.461) | 0.258 (0.253~0.262) | 0.57× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 0.347 (0.336~0.455) | 0.183 (0.180~0.187) | 0.53× | 변형이 빠름 |  |  |
| duckdb | S | cold | `silver_day` q3_language_trends | `silver_hourly` q3_language_trends | 1.282 (1.253~1.352) | 0.492 (0.488~0.502) | 0.38× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day` q3_language_trends | `silver_hourly` q3_language_trends | 1.039 (1.030~1.042) | 0.408 (0.402~0.416) | 0.39× | 변형이 빠름 |  |  |
| duckdb | M | cold | `silver_day` q1_trending_repos | `silver_hourly` q1_trending_repos | 3.790 (3.752~3.829) | 3.595 (3.521~3.634) | 0.95× | 변형이 빠름 |  |  |
| duckdb | M | warm | `silver_day` q1_trending_repos | `silver_hourly` q1_trending_repos | 3.703 (3.567~3.775) | 3.346 (3.301~3.409) | 0.90× | 변형이 빠름 |  |  |
| duckdb | M | cold | `silver_day` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 1.366 (1.359~1.396) | 1.300 (1.278~1.392) | 0.95× | 차이 없음 |  |  |
| duckdb | M | warm | `silver_day` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 1.251 (1.247~1.300) | 1.122 (1.109~1.171) | 0.90× | 변형이 빠름 |  |  |
| duckdb | M | cold | `silver_day` q3_language_trends | `silver_hourly` q3_language_trends | 3.572 (3.409~3.580) | 2.794 (2.757~2.884) | 0.78× | 변형이 빠름 |  |  |
| duckdb | M | warm | `silver_day` q3_language_trends | `silver_hourly` q3_language_trends | 3.233 (3.224~3.378) | 2.491 (2.469~2.571) | 0.77× | 변형이 빠름 |  |  |

![E2](phase5_E2.png)

## E2a: 파일 수는 같고(하루 1개) 행 그룹 수만 다름: 1개 vs 약 24개 (Q1~Q3)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day` q1_trending_repos | `silver_day_rg24` q1_trending_repos | 1.081 (1.032~1.117) | 0.665 (0.662~0.668) | 0.62× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day` q1_trending_repos | `silver_day_rg24` q1_trending_repos | 0.878 (0.867~0.910) | 0.592 (0.585~0.614) | 0.67× | 변형이 빠름 |  |  |
| duckdb | S | cold | `silver_day` q2_contributor_retention | `silver_day_rg24` q2_contributor_retention | 0.453 (0.449~0.461) | 0.293 (0.289~0.303) | 0.65× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day` q2_contributor_retention | `silver_day_rg24` q2_contributor_retention | 0.347 (0.336~0.455) | 0.217 (0.214~0.219) | 0.63× | 변형이 빠름 |  |  |
| duckdb | S | cold | `silver_day` q3_language_trends | `silver_day_rg24` q3_language_trends | 1.282 (1.253~1.352) | 0.572 (0.557~0.614) | 0.45× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day` q3_language_trends | `silver_day_rg24` q3_language_trends | 1.039 (1.030~1.042) | 0.487 (0.479~0.497) | 0.47× | 변형이 빠름 |  |  |
| duckdb | M | cold | `silver_day` q1_trending_repos | `silver_day_rg24` q1_trending_repos | 3.790 (3.752~3.829) | 3.951 (3.928~4.058) | 1.04× | 차이 없음 |  |  |
| duckdb | M | warm | `silver_day` q1_trending_repos | `silver_day_rg24` q1_trending_repos | 3.703 (3.567~3.775) | 3.697 (3.669~3.766) | 1.00× | 차이 없음 |  |  |
| duckdb | M | cold | `silver_day` q2_contributor_retention | `silver_day_rg24` q2_contributor_retention | 1.366 (1.359~1.396) | 1.494 (1.477~1.538) | 1.09× | 변형이 느림 |  |  |
| duckdb | M | warm | `silver_day` q2_contributor_retention | `silver_day_rg24` q2_contributor_retention | 1.251 (1.247~1.300) | 1.270 (1.243~1.293) | 1.02× | 차이 없음 |  |  |
| duckdb | M | cold | `silver_day` q3_language_trends | `silver_day_rg24` q3_language_trends | 3.572 (3.409~3.580) | 3.307 (3.276~3.592) | 0.93× | 변형이 빠름 |  |  |
| duckdb | M | warm | `silver_day` q3_language_trends | `silver_day_rg24` q3_language_trends | 3.233 (3.224~3.378) | 2.917 (2.868~2.937) | 0.90× | 변형이 빠름 |  |  |

![E2a](phase5_E2a.png)

## E2b: 행 그룹 수는 비슷하고 파일 수가 다름: 하루 1개 vs 24개 (Q1~Q3)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day_rg24` q1_trending_repos | `silver_hourly` q1_trending_repos | 0.665 (0.662~0.668) | 0.590 (0.582~0.615) | 0.89× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day_rg24` q1_trending_repos | `silver_hourly` q1_trending_repos | 0.592 (0.585~0.614) | 0.511 (0.503~0.522) | 0.86× | 변형이 빠름 |  |  |
| duckdb | S | cold | `silver_day_rg24` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 0.293 (0.289~0.303) | 0.258 (0.253~0.262) | 0.88× | 차이 없음 |  |  |
| duckdb | S | warm | `silver_day_rg24` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 0.217 (0.214~0.219) | 0.183 (0.180~0.187) | 0.84× | 차이 없음 |  |  |
| duckdb | S | cold | `silver_day_rg24` q3_language_trends | `silver_hourly` q3_language_trends | 0.572 (0.557~0.614) | 0.492 (0.488~0.502) | 0.86× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day_rg24` q3_language_trends | `silver_hourly` q3_language_trends | 0.487 (0.479~0.497) | 0.408 (0.402~0.416) | 0.84× | 변형이 빠름 |  |  |
| duckdb | M | cold | `silver_day_rg24` q1_trending_repos | `silver_hourly` q1_trending_repos | 3.951 (3.928~4.058) | 3.595 (3.521~3.634) | 0.91× | 변형이 빠름 |  |  |
| duckdb | M | warm | `silver_day_rg24` q1_trending_repos | `silver_hourly` q1_trending_repos | 3.697 (3.669~3.766) | 3.346 (3.301~3.409) | 0.91× | 변형이 빠름 |  |  |
| duckdb | M | cold | `silver_day_rg24` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 1.494 (1.477~1.538) | 1.300 (1.278~1.392) | 0.87× | 변형이 빠름 |  |  |
| duckdb | M | warm | `silver_day_rg24` q2_contributor_retention | `silver_hourly` q2_contributor_retention | 1.270 (1.243~1.293) | 1.122 (1.109~1.171) | 0.88× | 변형이 빠름 |  |  |
| duckdb | M | cold | `silver_day_rg24` q3_language_trends | `silver_hourly` q3_language_trends | 3.307 (3.276~3.592) | 2.794 (2.757~2.884) | 0.84× | 변형이 빠름 |  |  |
| duckdb | M | warm | `silver_day_rg24` q3_language_trends | `silver_hourly` q3_language_trends | 2.917 (2.868~2.937) | 2.491 (2.469~2.571) | 0.85× | 변형이 빠름 |  |  |

![E2b](phase5_E2b.png)

## E3: 정렬 없음 vs 하루 안에서 repo_id 정렬 (Q6 저장소 하나)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day_rg24` q6_one_repo | `silver_day_sorted` q6_one_repo | 0.118 (0.110~0.199) | 0.041 (0.040~0.042) | 0.35× | 변형이 빠름 |  |  |
| duckdb | S | warm | `silver_day_rg24` q6_one_repo | `silver_day_sorted` q6_one_repo | 0.047 (0.046~0.048) | 0.009 (0.007~0.009) | 0.19× | 차이 없음 |  |  |
| duckdb | M | cold | `silver_day_rg24` q6_one_repo | `silver_day_sorted` q6_one_repo | 1.563 (1.551~1.576) | 0.054 (0.051~0.056) | 0.03× | 변형이 빠름 |  |  |
| duckdb | M | warm | `silver_day_rg24` q6_one_repo | `silver_day_sorted` q6_one_repo | 0.278 (0.271~0.290) | 0.016 (0.016~0.017) | 0.06× | 변형이 빠름 |  |  |

![E3](phase5_E3.png)

## E4: 모든 칸 vs 두 칸 (Q7a vs Q7b, 같은 테이블)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 1.159 (1.135~1.219) | 0.129 (0.119~0.136) | 0.11× | 변형이 빠름 | 불안정, 방향 확정 0.10~0.11× |  |
| duckdb | S | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 0.733 (0.722~0.768) | 0.064 (0.062~0.086) | 0.09× | 변형이 빠름 |  |  |
| duckdb | M | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 5.812 (5.425~5.844) | 0.277 (0.251~0.482) | 0.05× | 변형이 빠름 | 불안정, 방향 확정 0.05~0.05× |  |
| duckdb | M | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 2.190 (2.154~2.303) | 0.191 (0.190~0.199) | 0.09× | 변형이 빠름 |  |  |
| duckdb | L | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 26.580 (26.211~26.651) | 2.741 (2.733~2.910) | 0.10× | 변형이 빠름 |  |  |
| duckdb | L | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 9.381 (9.201~9.400) | 0.748 (0.734~0.765) | 0.08× | 변형이 빠름 |  |  |
| athena | S | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 4.116 (3.874~5.417) | 1.490 (1.257~2.173) | 0.36× | 변형이 빠름 |  | 116.6 → 13.9 |
| athena | S | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 4.073 (3.891~4.091) | 1.493 (1.260~2.380) | 0.37× | 변형이 빠름 |  | 116.6 → 13.9 |
| athena | M | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 9.073 (7.991~11.039) | 1.489 (1.475~2.353) | 0.16× | 변형이 빠름 |  | 794.9 → 96.3 |
| athena | M | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 8.459 (8.002~9.564) | 1.692 (1.475~2.601) | 0.20× | 변형이 빠름 |  | 794.9 → 96.3 |
| athena | L | cold | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 9.095 (5.165~10.642) | 2.559 (1.926~3.883) | 0.28× | 변형이 빠름 | 불안정, 방향 확정 0.20~0.28× | 3,514.8 → 430.3 |
| athena | L | warm | `silver_day` q7a_all_columns | `silver_day` q7b_two_columns | 8.882 (5.205~12.120) | 2.125 (1.677~2.812) | 0.24× | 변형이 빠름 |  | 3,514.8 → 430.3 |

![E4](phase5_E4.png)

## E5: silver 타입 칸 vs bronze JSON 파싱 (Q4 라벨)

| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |
|---|---|---|---|---|---|---|---|---|---|---|
| duckdb | S | cold | `silver_day` q4_label_usage | `bronze_day` q4_label_usage | 0.045 (0.043~0.060) | 2.323 (1.970~2.359) | 51.62× | 변형이 느림 |  |  |
| duckdb | S | warm | `silver_day` q4_label_usage | `bronze_day` q4_label_usage | 0.007 (0.006~0.007) | 0.516 (0.493~0.524) | 73.71× | 변형이 느림 |  |  |
| duckdb | M | cold | `silver_day` q4_label_usage | `bronze_day` q4_label_usage | 0.052 (0.049~0.065) | 17.595 (17.451~17.649) | 338.37× | 변형이 느림 |  |  |
| duckdb | M | warm | `silver_day` q4_label_usage | `bronze_day` q4_label_usage | 0.011 (0.011~0.011) | 3.119 (3.066~3.125) | 283.55× | 변형이 느림 |  |  |

![E5](phase5_E5.png)

## 근거: 파일·행 그룹 구조 (`files_*`)

| 레이아웃 | 규모 | 테이블 | 파일 | 행 그룹 | 바이트 | 행 그룹당 행 수 (최소~최대) |
|---|---|---|---|---|---|---|
| `bronze_day` | M | bronze_events | 7 | 28 | 3,033,526,128 | 271,308~1,232,896 |
| `bronze_day` | S | bronze_events | 1 | 4 | 434,134,123 | 365,658~1,193,984 |
| `silver_day` | L | silver_events | 30 | 30 | 3,514,830,324 | 3,721,293~4,092,879 |
| `silver_day` | L | silver_pr_labels | 30 | 30 | 4,354,654 | 1,981~27,472 |
| `silver_day` | M | silver_events | 7 | 7 | 794,883,518 | 3,881,678~4,064,217 |
| `silver_day` | M | silver_pr_labels | 7 | 7 | 693,021 | 3,039~5,431 |
| `silver_day` | S | silver_events | 1 | 1 | 116,619,841 | 3,927,554~3,927,554 |
| `silver_day` | S | silver_pr_labels | 1 | 1 | 104,621 | 4,542~4,542 |
| `silver_day_rg24` | M | silver_events | 7 | 167 | 765,680,307 | 29,054~169,500 |
| `silver_day_rg24` | S | silver_events | 1 | 24 | 112,270,059 | 29,054~169,500 |
| `silver_day_sorted` | M | silver_events | 7 | 167 | 414,846,581 | 29,054~169,500 |
| `silver_day_sorted` | S | silver_events | 1 | 24 | 60,033,073 | 29,054~169,500 |
| `silver_hourly` | M | silver_events | 168 | 168 | 579,048,508 | 139,191~174,171 |
| `silver_hourly` | S | silver_events | 24 | 24 | 84,046,524 | 149,589~173,986 |
| `silver_nopart` | M | silver_events | 4 | 8 | 873,173,654 | 2,343,700~4,256,099 |
| `silver_nopart` | S | silver_events | 1 | 1 | 116,659,350 | 3,927,554~3,927,554 |

## 근거: DuckDB 쿼리 프로파일 (`explain_duckdb_*`)

| 레이아웃 | 규모 | 쿼리 | 스캔 연산자 | 읽은 파일 | 스캔이 내보낸 행 |
|---|---|---|---|---|---|
| `bronze_day` | M | q4_label_usage | 1 | 7 | 42,031 |
| `bronze_day` | S | q4_label_usage | 1 | 1 | 6,545 |
| `silver_day` | L | q1_trending_repos | 1 | 30 | 118,816,990 |
| `silver_day` | L | q2_contributor_retention | 1 | 30 | 118,816,990 |
| `silver_day` | L | q3_language_trends | 1 | 30 | 118,816,990 |
| `silver_day` | L | q4_label_usage | 1 | 30 | 218,514 |
| `silver_day` | L | q5_one_day | 1 | 1 | 3,927,554 |
| `silver_day` | L | q6_one_repo | 1 | 30 | 193,904 |
| `silver_day` | L | q7a_all_columns | 1 | 30 | 118,816,990 |
| `silver_day` | L | q7b_two_columns | 1 | 30 | 118,816,990 |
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
| `silver_day_rg24` | M | q1_trending_repos | 1 | 7 | 27,849,189 |
| `silver_day_rg24` | M | q2_contributor_retention | 1 | 7 | 27,849,189 |
| `silver_day_rg24` | M | q3_language_trends | 1 | 7 | 27,849,189 |
| `silver_day_rg24` | M | q6_one_repo | 1 | 7 | 41,581 |
| `silver_day_rg24` | S | q1_trending_repos | 1 | 1 | 3,927,554 |
| `silver_day_rg24` | S | q2_contributor_retention | 1 | 1 | 3,927,554 |
| `silver_day_rg24` | S | q3_language_trends | 1 | 1 | 3,927,554 |
| `silver_day_rg24` | S | q6_one_repo | 1 | 1 | 5,572 |
| `silver_day_sorted` | M | q6_one_repo | 1 | 7 | 41,581 |
| `silver_day_sorted` | S | q6_one_repo | 1 | 1 | 5,572 |
| `silver_hourly` | M | q1_trending_repos | 1 | 168 | 27,849,189 |
| `silver_hourly` | M | q2_contributor_retention | 1 | 168 | 27,849,189 |
| `silver_hourly` | M | q3_language_trends | 1 | 168 | 27,849,189 |
| `silver_hourly` | S | q1_trending_repos | 1 | 24 | 3,927,554 |
| `silver_hourly` | S | q2_contributor_retention | 1 | 24 | 3,927,554 |
| `silver_hourly` | S | q3_language_trends | 1 | 24 | 3,927,554 |
| `silver_nopart` | M | q5_one_day | 1 | 4 | 3,927,554 |
| `silver_nopart` | S | q5_one_day | 1 | 1 | 3,927,554 |
