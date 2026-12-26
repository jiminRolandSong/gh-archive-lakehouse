# 6단계 엔진 비교 결과

> 자동 생성 (`bench/report/engine_report.py`, 2026-12-26 01:08 UTC, git `809cfd1`, since 20261225T140343Z). 손으로 고치지 않는다.

- 테이블 고정(silver_day), 엔진만 바꿈 (CLAUDE.md §5-9). 실행 이름·규모마다 가장 최근 실행, 대표값 = 중앙값.
- 판정: 차이가 재현성 임계값(로컬 5% 또는 0.05초, Athena 15% 또는 0.5초) 안이면 **차이 없음** (ADR-030).
- **10분 초과** = 실행 제한을 넘어 멈춘 칸. 시간·비용이 없고 가장 빠름 비교에서 빠진다 (ADR-033 결정 8).
- 표시: **무효** = 정합성 mismatch·unstable, **불안정** = 재현성 판정 실패. 표시된 칸으로는 결론을 내지 않는다.
- 가장 빠름 칸의 **방향 확정** = 모든 회차에서 같은 실행이 가장 빨랐고 두 번째보다 1.3배 이상 빨랐다. 불안정 칸이 섞여 있어도 "가장 빠름"은 결론으로 쓴다 (ADR-032). 범위는 회차별 격차.

## 조건 (엔진마다 실행 위치·과금 방식이 다르다, 설계 §0)

| 실행 | 엔진 버전 | 하드웨어 | 데이터 위치 | 비용 기준 |
|---|---|---|---|---|
| `athena/silver_day` | Athena engine version 3 | Athena serverless, workgroup gh-archive (client: EC2 m7i.xlarge) | s3 us-east-1 (gh_archive_bench_silver_day_l) | 스캔 TB × $5.0 (쿼리당 최소 10MB, 2026-11-29) |
| `duckdb/silver_day` | 1.5.5 | EC2 m7i.xlarge, gp3 100GB, 3000 IOPS, 125MB/s | local copy of gh_archive_bench_silver_day_l (same-region S3 → EC2, transfer cost 0) | EC2 시간당 $0.2016 × 실행 시간 (2026-11-22) |
| `postgres/silver_day/heap` | 16.16 | EC2 m7i.xlarge, gp3 100GB, 3000 IOPS, 125MB/s | local postgres schema silver_day_l_heap (loaded by bench/pg_load.py) | EC2 시간당 $0.2016 × 실행 시간 (2026-11-22) |
| `postgres/silver_day/index` | 16.16 | EC2 m7i.xlarge, gp3 100GB, 3000 IOPS, 125MB/s | local postgres schema silver_day_l_index (loaded by bench/pg_load.py) | EC2 시간당 $0.2016 × 실행 시간 (2026-11-22) |
| `snowflake_native` | 10.42.104 | Snowflake warehouse X-Small | snowflake:GH_ARCHIVE.BENCH | 1 크레딧/시간 × $2.25 (60초 최소 과금) |

## 엔진 비교 (silver_day, 초 중앙값 (최소~최대) · 쿼리당 비용 · Athena 스캔)

### S · cold

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 1.081 (1.032~1.117) · $0.000061 | 3.242 (2.779~3.862) · $0.000153 · 33.0MB **불안정** | - | - | `duckdb/silver_day` · 방향 확정 3.00~3.52× |
| q2_contributor_retention | 0.453 (0.449~0.461) · $0.000025 | 2.576 (2.138~2.982) · $0.000091 · 19.4MB | - | - | `duckdb/silver_day` · 방향 확정 4.77~5.69× |
| q3_language_trends | 1.282 (1.253~1.352) · $0.000072 | 2.776 (2.558~4.519) · $0.000291 · 63.1MB | - | - | `duckdb/silver_day` · 방향 확정 2.08~2.17× |
| q4_label_usage | 0.045 (0.043~0.060) · $0.000003 | 1.268 (1.040~1.512) · $0.000048 · 0.0MB | - | - | `duckdb/silver_day` · 방향 확정 21.92~28.18× |
| q5_one_day | 0.648 (0.634~0.671) · $0.000036 **불안정** | 2.569 (1.920~2.780) · $0.000124 · 26.6MB **불안정** | - | - | `duckdb/silver_day` · 방향 확정 2.70~3.96× |
| q6_one_repo | 0.253 (0.241~0.274) · $0.000014 | 1.717 (1.689~2.561) · $0.000153 · 33.0MB | - | - | `duckdb/silver_day` · 방향 확정 6.79~6.81× |
| q7a_all_columns | 1.159 (1.135~1.219) · $0.000065 **불안정** | 4.116 (3.874~5.417) · $0.000534 · 116.6MB | - | - | `duckdb/silver_day` · 방향 확정 3.24~3.55× |
| q7b_two_columns | 0.129 (0.119~0.136) · $0.000007 | 1.490 (1.257~2.173) · $0.000067 · 13.9MB | - | - | `duckdb/silver_day` · 방향 확정 11.35~11.55× |

![S cold](phase6_S_cold.png)

### S · warm

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 0.878 (0.867~0.910) · $0.000049 | 3.288 (2.578~4.534) · $0.000153 · 33.0MB | - | - | `duckdb/silver_day` · 방향 확정 3.41~3.74× |
| q2_contributor_retention | 0.347 (0.336~0.455) · $0.000019 | 2.570 (2.146~4.770) · $0.000091 · 19.4MB | - | - | `duckdb/silver_day` · 방향 확정 7.41~8.07× |
| q3_language_trends | 1.039 (1.030~1.042) · $0.000058 | 2.792 (2.542~5.818) · $0.000291 · 63.1MB | - | - | `duckdb/silver_day` · 방향 확정 2.69~2.85× |
| q4_label_usage | 0.007 (0.006~0.007) · $0.000000 | 1.264 (1.036~1.267) · $0.000048 · 0.0MB | - | - | `duckdb/silver_day` · 방향 확정 180.57~217.67× |
| q5_one_day | 0.494 (0.481~0.500) · $0.000028 | 1.914 (1.702~2.568) · $0.000124 · 26.6MB **불안정** | - | - | `duckdb/silver_day` · 방향 확정 3.87~5.11× |
| q6_one_repo | 0.108 (0.108~0.110) · $0.000006 | 1.920 (1.697~2.380) · $0.000153 · 33.0MB | - | - | `duckdb/silver_day` · 방향 확정 17.61~17.78× |
| q7a_all_columns | 0.733 (0.722~0.768) · $0.000041 | 4.073 (3.891~4.091) · $0.000534 · 116.6MB | - | - | `duckdb/silver_day` · 방향 확정 5.53~5.56× |
| q7b_two_columns | 0.064 (0.062~0.086) · $0.000004 | 1.493 (1.260~2.380) · $0.000067 · 13.9MB | - | - | `duckdb/silver_day` · 방향 확정 21.03~23.33× |

![S warm](phase6_S.png)

### M · cold

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 3.790 (3.752~3.829) · $0.000212 | 4.131 (3.713~5.255) · $0.001044 · 228.8MB | 37.528 (37.237~37.646) · $0.002102 | 228.662 (226.786~229.256) · $0.012805 | `duckdb/silver_day` |
| q2_contributor_retention | 1.366 (1.359~1.396) · $0.000077 | 3.234 (2.797~4.327) · $0.000615 · 135.0MB | 29.422 (29.038~29.651) · $0.001648 | 29.491 (29.120~29.613) · $0.001651 | `duckdb/silver_day` · 방향 확정 2.23~2.37× |
| q3_language_trends | 3.572 (3.409~3.580) · $0.000200 | 4.307 (3.035~4.506) · $0.001945 · 427.5MB | 54.871 (54.460~56.011) · $0.003073 | 55.137 (54.766~55.226) · $0.003088 | `duckdb/silver_day` |
| q4_label_usage | 0.052 (0.049~0.065) · $0.000003 | 1.485 (1.266~1.925) · $0.000048 · 0.3MB | 0.105 (0.103~0.108) · $0.000006 | 0.107 (0.105~0.124) · $0.000006 | `duckdb/silver_day` · 방향 확정 1.68~2.02× |
| q5_one_day | 0.680 (0.665~0.681) · $0.000038 | 1.911 (1.679~2.376) · $0.000124 · 26.6MB | 26.829 (26.569~26.977) · $0.001502 | 22.558 (22.412~22.634) · $0.001263 | `duckdb/silver_day` · 방향 확정 2.81~3.42× |
| q6_one_repo | 1.137 (1.104~1.451) · $0.000064 **불안정** | 2.163 (1.695~4.545) · $0.001044 · 228.8MB | 24.497 (24.096~24.566) · $0.001372 | 24.335 (24.114~25.121) · $0.001363 | `duckdb/silver_day` · 방향 확정 1.53~1.90× |
| q7a_all_columns | 5.812 (5.425~5.844) · $0.000325 **불안정** | 9.073 (7.991~11.039) · $0.003619 · 794.9MB | 24.486 (24.103~24.579) · $0.001371 | 24.145 (24.097~24.607) · $0.001352 | `duckdb/silver_day` · 방향 확정 1.56~1.59× |
| q7b_two_columns | 0.277 (0.251~0.482) · $0.000016 | 1.489 (1.475~2.353) · $0.000439 · 96.3MB | 24.124 (24.080~24.594) · $0.001351 | 24.093 (24.085~24.139) · $0.001349 | `duckdb/silver_day` · 방향 확정 5.38~7.45× |

![M cold](phase6_M_cold.png)

### M · warm

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 3.703 (3.567~3.775) · $0.000207 | 3.951 (3.731~5.234) · $0.001044 · 228.8MB | 24.248 (24.226~24.484) · $0.001358 | 41.939 (41.695~42.082) · $0.002349 | `duckdb/silver_day` |
| q2_contributor_retention | 1.251 (1.247~1.300) · $0.000070 | 3.234 (2.801~5.198) · $0.000615 · 135.0MB **불안정** | 13.871 (13.696~14.378) · $0.000777 | 14.080 (13.990~14.141) · $0.000788 | `duckdb/silver_day` · 방향 확정 2.59~3.15× |
| q3_language_trends | 3.233 (3.224~3.378) · $0.000181 | 3.669 (3.262~4.593) · $0.001945 · 427.5MB **불안정** | 35.169 (34.826~36.110) · $0.001969 | 35.241 (35.134~35.563) · $0.001973 | `duckdb/silver_day` |
| q4_label_usage | 0.011 (0.011~0.011) · $0.000001 | 1.283 (1.048~2.367) · $0.000048 · 0.3MB | 0.067 (0.065~0.070) · $0.000004 | 0.068 (0.066~0.070) · $0.000004 | `duckdb/silver_day` · 방향 확정 6.00~6.09× |
| q5_one_day | 0.516 (0.510~0.536) · $0.000029 | 1.708 (1.686~2.146) · $0.000124 · 26.6MB | 3.375 (3.347~3.424) · $0.000189 | 6.122 (6.047~6.312) · $0.000343 | `duckdb/silver_day` · 방향 확정 3.31~3.81× |
| q6_one_repo | 0.345 (0.332~0.360) · $0.000019 | 1.959 (1.707~3.235) · $0.001044 · 228.8MB **불안정** | 0.779 (0.765~0.810) · $0.000044 | 0.121 (0.120~0.124) · $0.000007 | `postgres/silver_day/index` · 방향 확정 2.67~2.85× |
| q7a_all_columns | 2.190 (2.154~2.303) · $0.000123 | 8.459 (8.002~9.564) · $0.003619 · 794.9MB | 3.772 (3.761~3.783) · $0.000211 | 4.013 (3.960~4.099) · $0.000225 | `duckdb/silver_day` · 방향 확정 1.72~1.74× |
| q7b_two_columns | 0.191 (0.190~0.199) · $0.000011 | 1.692 (1.475~2.601) · $0.000439 · 96.3MB | 1.074 (1.067~1.087) · $0.000060 | 1.285 (1.276~1.321) · $0.000072 | `duckdb/silver_day` · 방향 확정 5.57~5.62× |

![M warm](phase6_M.png)

### L · cold

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 18.828 (18.723~19.121) · $0.001054 | 5.844 (4.712~6.080) · $0.004559 · 1,001.7MB | 195.639 (193.909~200.059) · $0.010956 | 196.069 (193.879~198.579) · $0.010980 | `athena/silver_day` · 방향 확정 3.22~3.26× |
| q2_contributor_retention | 5.941 (5.886~6.002) · $0.000333 | 4.753 (3.464~5.643) · $0.002661 · 584.7MB **불안정** | - | - | `athena/silver_day` |
| q3_language_trends | 16.874 (16.779~17.159) · $0.000945 | 7.150 (3.952~8.516) · $0.008702 · 1,913.4MB **불안정** | - | - | `athena/silver_day` · 방향 확정 1.83~2.36× |
| q4_label_usage | 0.096 (0.091~0.117) · $0.000005 | 1.726 (1.495~2.169) · $0.000048 · 2.0MB | - | - | `duckdb/silver_day` · 방향 확정 17.98~20.83× |
| q5_one_day | 0.689 (0.661~0.708) · $0.000039 | 1.927 (1.907~3.008) · $0.000124 · 26.6MB | 110.438 (110.038~110.507) · $0.006185 | 21.286 (21.277~21.466) · $0.001192 | `duckdb/silver_day` · 방향 확정 2.80~2.81× |
| q6_one_repo | 7.122 (7.102~7.532) · $0.000399 | 2.571 (1.906~3.923) · $0.004559 · 1,001.7MB | 107.657 (107.620~107.673) · $0.006029 | 58.414 (58.412~58.869) · $0.003271 | `athena/silver_day` · 방향 확정 2.37~2.77× |
| q7a_all_columns | 26.580 (26.211~26.651) · $0.001488 | 9.095 (5.165~10.642) · $0.015984 · 3,514.8MB | - | - | `athena/silver_day` · 방향 확정 2.80~2.92× |
| q7b_two_columns | 2.741 (2.733~2.910) · $0.000153 | 2.559 (1.926~3.883) · $0.001960 · 430.3MB **불안정** | - | - | `athena/silver_day` |

![L cold](phase6_L_cold.png)

### L · warm

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 18.291 (18.257~18.501) · $0.001024 | 6.050 (5.417~15.666) · $0.004559 · 1,001.7MB **불안정** | 137.106 (130.378~162.002) · $0.007678 | 190.913 (188.529~193.527) · $0.010691 **불안정** | `athena/silver_day` · 방향 확정 2.32~3.02× |
| q2_contributor_retention | 5.290 (5.257~5.301) · $0.000296 | 4.984 (3.916~11.344) · $0.002661 · 584.7MB | - | - | `athena/silver_day` |
| q3_language_trends | 14.174 (13.988~14.343) · $0.000794 | 8.075 (7.358~10.277) · $0.008702 · 1,913.4MB | - | - | `athena/silver_day` · 방향 확정 1.63~1.76× |
| q4_label_usage | 0.045 (0.043~0.050) · $0.000003 | 1.719 (1.566~1.754) · $0.000048 · 2.0MB | - | - | `duckdb/silver_day` · 방향 확정 38.20~45.61× |
| q5_one_day | 0.526 (0.511~0.542) · $0.000029 | 2.027 (1.895~3.208) · $0.000124 · 26.6MB | 5.731 (5.514~46.681) · $0.000321 **불안정** | 2.869 (2.792~2.917) · $0.000161 | `duckdb/silver_day` · 방향 확정 3.83~3.85× |
| q6_one_repo | 1.305 (1.272~1.317) · $0.000073 | 3.018 (2.136~4.757) · $0.004559 · 1,001.7MB | 3.347 (3.289~44.821) · $0.000187 **불안정** | 0.296 (0.293~0.300) · $0.000017 | `postgres/silver_day/index` · 방향 확정 4.16~4.41× |
| q7a_all_columns | 9.381 (9.201~9.400) · $0.000525 | 8.882 (5.205~12.120) · $0.015984 · 3,514.8MB | - | - | `athena/silver_day` |
| q7b_two_columns | 0.748 (0.734~0.765) · $0.000042 | 2.125 (1.677~2.812) · $0.001960 · 430.3MB | - | - | `duckdb/silver_day` · 방향 확정 2.84~3.41× |

![L warm](phase6_L.png)

## 이전 구조: Snowflake 네이티브 기준값 (엔진 비교 표와 따로, CLAUDE.md §5-13)

보관 결과 `20261128T063423Z` (Snowflake warehouse X-Small). 2026-11-29 제거, 다시 잴 수 없음 (ADR-027).

| 쿼리 | 모드 | 초 중앙값 (최소~최대) · 비용 · 스캔 |
|---|---|---|
| q1_trending_repos | cold | 2.362 (2.216~2.579) · $0.037500 · 179.5MB |
| q1_trending_repos | warm | 2.172 (2.023~2.217) · $0.001099 · 179.5MB |
| q2_contributor_retention | cold | 1.124 (1.072~2.410) · $0.037500 · 97.7MB |
| q2_contributor_retention | warm | 0.921 (0.913~1.617) · $0.000428 · 97.6MB |
| q3_language_trends | cold | 1.891 (1.883~2.504) · $0.037500 · 255.4MB |
| q3_language_trends | warm | 1.585 (1.570~1.706) · $0.000844 · 255.4MB |
| q4_label_usage | cold | 0.431 (0.414~0.548) · $0.037500 · 0.9MB |
| q4_label_usage | warm | 0.329 (0.326~0.418) · $0.000057 · 0.5MB |

## PG 기본값 vs ADR-028 설정 (설정이 실행 계획을 바꾼 사례, ADR-030 결정 3)

(측정 없음)

## DuckDB 로컬 사본 vs S3 직접 읽기 (네트워크 몫, ADR-011)

(측정 없음)

## 손익분기: 계속 켜 둔 EC2 vs Athena (웜, 쿼리 하나만 반복한다고 볼 때)

- EC2 고정 비용 = 인스턴스 $0.2016/시간 + gp3 50GB ($0.08/GB·월) = **$0.2071/시간, 월 $151** (On-Demand, 할인 없음, 2026-12-06 조회, `bench/config/breakeven.toml`)
- 손익분기 = EC2 시간당 고정 비용 / Athena 쿼리당 비용. 한 시간에 이보다 많이 돌리면 EC2가 싸다.
- 처리 한도 = 3600초 / 그 엔진의 웜 중앙값 (한 번에 하나씩. 동시 실행은 재지 않았다). **닿음** = 처리 한도가 손익분기 이상이라 EC2 한 대로 손익분기를 넘길 수 있다.
- 불안정 표시는 처리 한도(실행 시간)에만 걸린다. Athena 쿼리당 비용은 스캔 바이트로 정해져 회차마다 같다.
- 빠진 것: S3 저장 비용(두 방식 모두 같음), 사본을 받는 시간, EC2 운영 인력, Athena 동시 실행 한도.

| 규모 | 쿼리 | EC2 엔진 | Athena 쿼리당 | 손익분기 (쿼리/시간) | 하루로 | 처리 한도 (쿼리/시간) | 닿음 |
|---|---|---|---|---|---|---|---|
| S | q1_trending_repos | `duckdb/silver_day` | $0.000153 | 1,357 | 32,570 | 4,100 | 예 |
| S | q2_contributor_retention | `duckdb/silver_day` | $0.000091 | 2,286 | 54,855 | 10,375 | 예 |
| S | q3_language_trends | `duckdb/silver_day` | $0.000291 | 712 | 17,086 | 3,465 | 예 |
| S | q4_label_usage | `duckdb/silver_day` | $0.000048 | 4,343 | 104,235 | 514,286 | 예 |
| S | q5_one_day | `duckdb/silver_day` | $0.000124 | 1,670 | 40,086 | 7,287 | 예 **불안정** |
| S | q6_one_repo | `duckdb/silver_day` | $0.000153 | 1,357 | 32,570 | 33,333 | 예 |
| S | q7a_all_columns | `duckdb/silver_day` | $0.000534 | 388 | 9,306 | 4,911 | 예 |
| S | q7b_two_columns | `duckdb/silver_day` | $0.000067 | 3,102 | 74,444 | 56,250 | 예 |
| M | q1_trending_repos | `duckdb/silver_day` | $0.001044 | 198 | 4,759 | 972 | 예 |
| M | q1_trending_repos | `postgres/silver_day/heap` | $0.001044 | 198 | 4,759 | 148 | 아니오 |
| M | q1_trending_repos | `postgres/silver_day/index` | $0.001044 | 198 | 4,759 | 86 | 아니오 |
| M | q2_contributor_retention | `duckdb/silver_day` | $0.000615 | 337 | 8,080 | 2,878 | 예 **불안정** |
| M | q2_contributor_retention | `postgres/silver_day/heap` | $0.000615 | 337 | 8,080 | 260 | 아니오 **불안정** |
| M | q2_contributor_retention | `postgres/silver_day/index` | $0.000615 | 337 | 8,080 | 256 | 아니오 **불안정** |
| M | q3_language_trends | `duckdb/silver_day` | $0.001945 | 106 | 2,555 | 1,114 | 예 **불안정** |
| M | q3_language_trends | `postgres/silver_day/heap` | $0.001945 | 106 | 2,555 | 102 | 아니오 **불안정** |
| M | q3_language_trends | `postgres/silver_day/index` | $0.001945 | 106 | 2,555 | 102 | 아니오 **불안정** |
| M | q4_label_usage | `duckdb/silver_day` | $0.000048 | 4,343 | 104,235 | 327,273 | 예 |
| M | q4_label_usage | `postgres/silver_day/heap` | $0.000048 | 4,343 | 104,235 | 53,731 | 예 |
| M | q4_label_usage | `postgres/silver_day/index` | $0.000048 | 4,343 | 104,235 | 52,941 | 예 |
| M | q5_one_day | `duckdb/silver_day` | $0.000124 | 1,670 | 40,086 | 6,977 | 예 |
| M | q5_one_day | `postgres/silver_day/heap` | $0.000124 | 1,670 | 40,086 | 1,067 | 아니오 |
| M | q5_one_day | `postgres/silver_day/index` | $0.000124 | 1,670 | 40,086 | 588 | 아니오 |
| M | q6_one_repo | `duckdb/silver_day` | $0.001044 | 198 | 4,759 | 10,435 | 예 **불안정** |
| M | q6_one_repo | `postgres/silver_day/heap` | $0.001044 | 198 | 4,759 | 4,621 | 예 **불안정** |
| M | q6_one_repo | `postgres/silver_day/index` | $0.001044 | 198 | 4,759 | 29,752 | 예 **불안정** |
| M | q7a_all_columns | `duckdb/silver_day` | $0.003619 | 57 | 1,373 | 1,644 | 예 |
| M | q7a_all_columns | `postgres/silver_day/heap` | $0.003619 | 57 | 1,373 | 954 | 예 |
| M | q7a_all_columns | `postgres/silver_day/index` | $0.003619 | 57 | 1,373 | 897 | 예 |
| M | q7b_two_columns | `duckdb/silver_day` | $0.000439 | 472 | 11,329 | 18,848 | 예 |
| M | q7b_two_columns | `postgres/silver_day/heap` | $0.000439 | 472 | 11,329 | 3,352 | 예 |
| M | q7b_two_columns | `postgres/silver_day/index` | $0.000439 | 472 | 11,329 | 2,802 | 예 |
| L | q1_trending_repos | `duckdb/silver_day` | $0.004559 | 45 | 1,090 | 197 | 예 **불안정** |
| L | q1_trending_repos | `postgres/silver_day/heap` | $0.004559 | 45 | 1,090 | 26 | 아니오 **불안정** |
| L | q1_trending_repos | `postgres/silver_day/index` | $0.004559 | 45 | 1,090 | 19 | 아니오 **불안정** |
| L | q2_contributor_retention | `duckdb/silver_day` | $0.002661 | 78 | 1,868 | 681 | 예 |
| L | q3_language_trends | `duckdb/silver_day` | $0.008702 | 24 | 571 | 254 | 예 |
| L | q4_label_usage | `duckdb/silver_day` | $0.000048 | 4,343 | 104,235 | 80,000 | 예 |
| L | q5_one_day | `duckdb/silver_day` | $0.000124 | 1,670 | 40,086 | 6,844 | 예 |
| L | q5_one_day | `postgres/silver_day/heap` | $0.000124 | 1,670 | 40,086 | 628 | 아니오 **불안정** |
| L | q5_one_day | `postgres/silver_day/index` | $0.000124 | 1,670 | 40,086 | 1,255 | 아니오 |
| L | q6_one_repo | `duckdb/silver_day` | $0.004559 | 45 | 1,090 | 2,759 | 예 |
| L | q6_one_repo | `postgres/silver_day/heap` | $0.004559 | 45 | 1,090 | 1,076 | 예 **불안정** |
| L | q6_one_repo | `postgres/silver_day/index` | $0.004559 | 45 | 1,090 | 12,162 | 예 |
| L | q7a_all_columns | `duckdb/silver_day` | $0.015984 | 13 | 311 | 384 | 예 |
| L | q7b_two_columns | `duckdb/silver_day` | $0.001960 | 106 | 2,536 | 4,813 | 예 |

## PostgreSQL 적재·인덱스 (CLAUDE.md §5-12)

| 규모 | PG 레이아웃 | 단계 | 대상 | 행 | 시간 (초) | 크기 (바이트) |
|---|---|---|---|---|---|---|
| L | heap | load | silver_events | 118,816,990 | 639.0 (CSV 98.9 + COPY 319.9 + VACUUM 220.2) | 14,232,748,032 |
| L | heap | load | silver_pr_labels | 218,514 | 0.4 (CSV 0.1 + COPY 0.3 + VACUUM 0.1) | 27,435,008 |
| L | index | index | silver_events_brin_created_at |  | 67.5 | 475,136 |
| L | index | index | silver_events_btree_repo_id |  | 66.5 | 1,016,627,200 |
| L | index | load | silver_events | 118,816,990 | 645.6 (CSV 102.3 + COPY 322.7 + VACUUM 220.6) | 14,232,748,032 |
| L | index | load | silver_pr_labels | 218,514 | 0.5 (CSV 0.1 + COPY 0.3 + VACUUM 0.1) | 27,435,008 |
| M | heap | load | silver_events | 27,849,189 | 100.0 (CSV 17.9 + COPY 73.6 + VACUUM 8.5) | 3,283,640,320 |
| M | heap | load | silver_pr_labels | 29,638 | 0.3 (CSV 0.0 + COPY 0.1 + VACUUM 0.1) | 3,842,048 |
| M | index | index | silver_events_brin_created_at |  | 2.8 | 122,880 |
| M | index | index | silver_events_btree_repo_id |  | 20.5 | 245,809,152 |
| M | index | load | silver_events | 27,849,189 | 98.3 (CSV 22.0 + COPY 68.1 + VACUUM 8.2) | 3,283,640,320 |
| M | index | load | silver_pr_labels | 29,638 | 0.5 (CSV 0.0 + COPY 0.3 + VACUUM 0.2) | 3,842,048 |

PG 실행 계획 (EXPLAIN ANALYZE, BUFFERS, SETTINGS): `explain_pg_q1_silver_day_l_heap_tuned_20261226T003642Z.txt`, `explain_pg_q1_silver_day_l_index_tuned_20261226T004910Z.txt`, `explain_pg_q1_silver_day_m_heap_default_20261205T060228Z.txt`, `explain_pg_q1_silver_day_m_heap_default_20261206T055616Z.txt`, `explain_pg_q1_silver_day_m_heap_tuned_20261205T060250Z.txt`, `explain_pg_q1_silver_day_m_heap_tuned_20261206T055931Z.txt`, `explain_pg_q1_silver_day_m_heap_tuned_20261226T003456Z.txt`, `explain_pg_q1_silver_day_m_index_default_20261206T055658Z.txt`, `explain_pg_q1_silver_day_m_index_tuned_20261205T060316Z.txt`, `explain_pg_q1_silver_day_m_index_tuned_20261206T055956Z.txt`, `explain_pg_q1_silver_day_m_index_tuned_20261226T004407Z.txt`, `explain_pg_q2_silver_day_m_heap_default_20261206T055805Z.txt`, `explain_pg_q2_silver_day_m_heap_tuned_20261206T060033Z.txt`, `explain_pg_q2_silver_day_m_heap_tuned_20261226T003537Z.txt`, `explain_pg_q2_silver_day_m_index_default_20261206T055814Z.txt`, `explain_pg_q2_silver_day_m_index_tuned_20261206T060047Z.txt`, `explain_pg_q2_silver_day_m_index_tuned_20261226T004801Z.txt`, `explain_pg_q3_silver_day_m_heap_default_20261206T055824Z.txt`, `explain_pg_q3_silver_day_m_heap_tuned_20261206T060101Z.txt`, `explain_pg_q3_silver_day_m_heap_tuned_20261226T003554Z.txt`, `explain_pg_q3_silver_day_m_index_default_20261206T055857Z.txt`, `explain_pg_q3_silver_day_m_index_tuned_20261206T060133Z.txt`, `explain_pg_q3_silver_day_m_index_tuned_20261226T004818Z.txt`, `explain_pg_q4_silver_day_m_heap_tuned_20261226T003632Z.txt`, `explain_pg_q4_silver_day_m_index_tuned_20261226T004856Z.txt`, `explain_pg_q5_silver_day_l_heap_tuned_20261226T004030Z.txt`, `explain_pg_q5_silver_day_l_index_tuned_20261226T005256Z.txt`, `explain_pg_q5_silver_day_m_heap_tuned_20261226T003632Z.txt`, `explain_pg_q5_silver_day_m_index_tuned_20261226T004857Z.txt`, `explain_pg_q6_silver_day_l_heap_tuned_20261226T004220Z.txt`, `explain_pg_q6_silver_day_l_index_tuned_20261226T005259Z.txt`, `explain_pg_q6_silver_day_m_heap_tuned_20261226T003635Z.txt`, `explain_pg_q6_silver_day_m_index_tuned_20261226T004903Z.txt`, `explain_pg_q7a_silver_day_m_heap_tuned_20261226T003636Z.txt`, `explain_pg_q7a_silver_day_m_index_tuned_20261226T004903Z.txt`, `explain_pg_q7b_silver_day_m_heap_tuned_20261226T003641Z.txt`, `explain_pg_q7b_silver_day_m_index_tuned_20261226T004908Z.txt`

