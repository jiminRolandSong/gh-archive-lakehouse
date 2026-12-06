# 6단계 엔진 비교 결과

> 자동 생성 (`bench/report/engine_report.py`, 2026-12-06 11:10 UTC, git `711a9f8`, until 20261206T061858Z). 손으로 고치지 않는다.

- 테이블 고정(silver_day), 엔진만 바꿈 (CLAUDE.md §5-9). 실행 이름·규모마다 가장 최근 실행, 대표값 = 중앙값.
- 판정: 차이가 재현성 임계값(로컬 5% 또는 0.05초, Athena 15% 또는 0.5초) 안이면 **차이 없음** (ADR-030).
- 표시: **무효** = 정합성 mismatch·unstable, **불안정** = 재현성 판정 실패. 표시된 칸으로는 결론을 내지 않는다.
- 가장 빠름 칸의 **방향 확정** = 모든 회차에서 같은 실행이 가장 빨랐고 두 번째보다 1.3배 이상 빨랐다. 불안정 칸이 섞여 있어도 "가장 빠름"은 결론으로 쓴다 (ADR-032). 범위는 회차별 격차.

## 조건 (엔진마다 실행 위치·과금 방식이 다르다, 설계 §0)

| 실행 | 엔진 버전 | 하드웨어 | 데이터 위치 | 비용 기준 |
|---|---|---|---|---|
| `athena/silver_day` | Athena engine version 3 | Athena serverless, workgroup gh-archive (client: EC2 m7i.xlarge) | s3 us-east-1 (gh_archive_bench_silver_day_m) | 스캔 TB × $5.0 (쿼리당 최소 10MB, 2026-11-29) |
| `duckdb/silver_day` | 1.5.5 | EC2 m7i.xlarge, gp3 50GB, 3000 IOPS, 125MB/s | local copy of gh_archive_bench_silver_day_m (same-region S3 → EC2, transfer cost 0) | EC2 시간당 $0.2016 × 실행 시간 (2026-11-22) |
| `duckdb/silver_day/s3` | 1.5.5 | EC2 m7i.xlarge, gp3 50GB, 3000 IOPS, 125MB/s | s3 us-east-1 direct read of gh_archive_bench_silver_day_m | EC2 시간당 $0.2016 × 실행 시간 (2026-11-22) |
| `postgres/silver_day/heap` | 16.16 | EC2 m7i.xlarge, gp3 50GB, 3000 IOPS, 125MB/s | local postgres schema silver_day_m_heap (loaded by bench/pg_load.py) | EC2 시간당 $0.2016 × 실행 시간 (2026-11-22) |
| `postgres/silver_day/heap/default` | 16.16 | EC2 m7i.xlarge, gp3 50GB, 3000 IOPS, 125MB/s | local postgres schema silver_day_m_heap (loaded by bench/pg_load.py) | EC2 시간당 $0.2016 × 실행 시간 (2026-11-22) |
| `postgres/silver_day/index` | 16.16 | EC2 m7i.xlarge, gp3 50GB, 3000 IOPS, 125MB/s | local postgres schema silver_day_m_index (loaded by bench/pg_load.py) | EC2 시간당 $0.2016 × 실행 시간 (2026-11-22) |
| `postgres/silver_day/index/default` | 16.16 | EC2 m7i.xlarge, gp3 50GB, 3000 IOPS, 125MB/s | local postgres schema silver_day_m_index (loaded by bench/pg_load.py) | EC2 시간당 $0.2016 × 실행 시간 (2026-11-22) |
| `snowflake_native` | 10.42.104 | Snowflake warehouse X-Small | snowflake:GH_ARCHIVE.BENCH | 1 크레딧/시간 × $2.25 (60초 최소 과금) |

## 엔진 비교 (silver_day, 초 중앙값 (최소~최대) · 쿼리당 비용 · Athena 스캔)

### S · cold

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 0.985 (0.977~0.991) · $0.000055 **불안정** | 3.228 (2.844~3.240) · $0.000153 · 33.0MB | - | - | `duckdb/silver_day` · 방향 확정 2.82~3.35× |
| q2_contributor_retention | 0.444 (0.443~0.451) · $0.000025 | 3.239 (2.370~3.732) · $0.000091 · 19.4MB | - | - | `duckdb/silver_day` · 방향 확정 7.20~7.79× |
| q3_language_trends | 1.200 (1.187~1.210) · $0.000067 **불안정** | 2.824 (2.798~4.107) · $0.000291 · 63.1MB **불안정** | - | - | `duckdb/silver_day` · 방향 확정 2.35~3.28× |
| q4_label_usage | 0.058 (0.057~0.059) · $0.000003 | 1.279 (1.264~1.907) · $0.000048 · 0.0MB | - | - | `duckdb/silver_day` · 방향 확정 21.83~22.05× |
| q5_one_day | 0.613 (0.602~0.622) · $0.000034 **불안정** | 2.584 (1.912~3.647) · $0.000124 · 26.6MB **불안정** | - | - | `duckdb/silver_day` · 방향 확정 2.95~4.22× |
| q6_one_repo | 0.269 (0.267~0.301) · $0.000015 | 1.926 (1.713~2.598) · $0.000153 · 33.0MB | - | - | `duckdb/silver_day` · 방향 확정 7.16~8.00× |
| q7a_all_columns | 1.143 (1.138~1.148) · $0.000064 **불안정** | 4.770 (4.102~5.426) · $0.000534 · 116.6MB | - | - | `duckdb/silver_day` · 방향 확정 3.46~4.17× |
| q7b_two_columns | 0.123 (0.123~0.124) · $0.000007 | 1.498 (1.290~1.708) · $0.000067 · 13.9MB | - | - | `duckdb/silver_day` · 방향 확정 11.17~12.18× |

![S cold](phase6_S_cold.png)

### S · warm

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 0.794 (0.787~0.839) · $0.000044 **불안정** | 3.223 (2.822~3.689) · $0.000153 · 33.0MB | - | - | `duckdb/silver_day` · 방향 확정 3.44~4.06× |
| q2_contributor_retention | 0.298 (0.296~0.299) · $0.000017 | 2.370 (2.190~2.922) · $0.000091 · 19.4MB | - | - | `duckdb/silver_day` · 방향 확정 6.99~7.95× |
| q3_language_trends | 0.919 (0.917~0.928) · $0.000051 **불안정** | 3.476 (2.802~5.882) · $0.000291 · 63.1MB **불안정** | - | - | `duckdb/silver_day` · 방향 확정 2.69~3.78× |
| q4_label_usage | 0.006 (0.005~0.006) · $0.000000 | 1.281 (1.065~1.511) · $0.000048 · 0.0MB | - | - | `duckdb/silver_day` · 방향 확정 209.17~213.50× |
| q5_one_day | 0.432 (0.430~0.442) · $0.000024 **불안정** | 2.354 (1.905~3.020) · $0.000124 · 26.6MB | - | - | `duckdb/silver_day` · 방향 확정 4.39~5.45× |
| q6_one_repo | 0.100 (0.100~0.100) · $0.000006 | 1.719 (1.692~2.592) · $0.000153 · 33.0MB | - | - | `duckdb/silver_day` · 방향 확정 17.19~23.43× |
| q7a_all_columns | 0.667 (0.664~0.716) · $0.000037 **불안정** | 4.111 (3.872~5.829) · $0.000534 · 116.6MB | - | - | `duckdb/silver_day` · 방향 확정 5.64~6.79× |
| q7b_two_columns | 0.057 (0.057~0.072) · $0.000003 | 1.701 (1.479~3.659) · $0.000067 · 13.9MB | - | - | `duckdb/silver_day` · 방향 확정 22.79~29.84× |

![S warm](phase6_S.png)

### M · cold

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 3.337 (3.299~3.387) · $0.000187 **불안정** | 5.477 (3.913~6.160) · $0.001044 · 228.8MB **불안정** | 35.876 (35.802~36.421) · $0.002009 **불안정** | 211.461 (210.935~215.421) · $0.011842 | `duckdb/silver_day` |
| q2_contributor_retention | 1.235 (1.213~1.429) · $0.000069 **불안정** | 3.645 (3.020~5.927) · $0.000615 · 135.0MB | 28.367 (28.302~28.507) · $0.001589 | 28.288 (28.068~28.418) · $0.001584 | `duckdb/silver_day` · 방향 확정 2.42~2.95× |
| q3_language_trends | 3.080 (3.033~3.534) · $0.000172 **불안정** | 3.679 (3.278~4.749) · $0.001945 · 427.5MB | 49.970 (49.366~50.133) · $0.002798 **불안정** | 48.028 (47.797~49.619) · $0.002690 | `duckdb/silver_day` |
| q4_label_usage | 0.064 (0.038~0.064) · $0.000004 | 1.362 (1.269~2.015) · $0.000048 · 0.3MB | - | - | `duckdb/silver_day` · 방향 확정 19.24~23.27× |
| q5_one_day | 0.608 (0.607~0.637) · $0.000034 **불안정** | 2.162 (1.897~3.199) · $0.000124 · 26.6MB | - | - | `duckdb/silver_day` · 방향 확정 3.56~3.98× |
| q6_one_repo | 1.137 (1.135~1.732) · $0.000064 | 2.184 (1.918~3.252) · $0.001044 · 228.8MB | - | - | `duckdb/silver_day` · 방향 확정 1.92~2.63× |
| q7a_all_columns | 5.558 (5.429~5.582) · $0.000311 | 9.556 (8.908~10.002) · $0.003619 · 794.9MB | - | - | `duckdb/silver_day` · 방향 확정 1.52~1.72× |
| q7b_two_columns | 0.697 (0.235~0.726) · $0.000039 **불안정** | 1.697 (1.481~2.596) · $0.000439 · 96.3MB | - | - | `duckdb/silver_day` · 방향 확정 2.43~7.58× |

![M cold](phase6_M_cold.png)

### M · warm

| 쿼리 | `duckdb/silver_day` | `athena/silver_day` | `postgres/silver_day/heap` | `postgres/silver_day/index` | 가장 빠름 |
|---|---|---|---|---|---|
| q1_trending_repos | 3.050 (3.038~3.182) · $0.000171 **불안정** | 5.482 (4.360~6.989) · $0.001044 · 228.8MB **불안정** | 21.865 (21.641~22.476) · $0.001224 **불안정** | 29.839 (29.371~30.393) · $0.001671 **불안정** | `duckdb/silver_day` |
| q2_contributor_retention | 1.072 (1.039~1.077) · $0.000060 **불안정** | 3.470 (2.991~4.737) · $0.000615 · 135.0MB | 11.284 (11.128~11.799) · $0.000632 **불안정** | 11.169 (11.150~11.288) · $0.000625 **불안정** | `duckdb/silver_day` · 방향 확정 3.03~3.42× |
| q3_language_trends | 2.760 (2.746~2.774) · $0.000155 **불안정** | 4.746 (3.647~7.843) · $0.001945 · 427.5MB **불안정** | 30.382 (29.457~31.854) · $0.001701 **불안정** | 29.427 (29.065~29.605) · $0.001648 | `duckdb/silver_day` |
| q4_label_usage | 0.010 (0.010~0.010) · $0.000001 | 1.280 (1.266~1.708) · $0.000048 · 0.3MB | - | - | `duckdb/silver_day` · 방향 확정 116.55~130.30× |
| q5_one_day | 0.436 (0.430~0.438) · $0.000024 **불안정** | 2.805 (1.937~3.689) · $0.000124 · 26.6MB **불안정** | - | - | `duckdb/silver_day` · 방향 확정 4.19~6.43× |
| q6_one_repo | 0.305 (0.301~0.309) · $0.000017 | 3.233 (3.019~3.468) · $0.001044 · 228.8MB **불안정** | - | - | `duckdb/silver_day` · 방향 확정 7.48~10.60× |
| q7a_all_columns | 1.920 (1.906~1.923) · $0.000108 **불안정** | 8.726 (8.229~10.424) · $0.003619 · 794.9MB | - | - | `duckdb/silver_day` · 방향 확정 4.34~4.54× |
| q7b_two_columns | 0.174 (0.173~0.175) · $0.000010 | 1.724 (1.491~2.351) · $0.000439 · 96.3MB **불안정** | - | - | `duckdb/silver_day` · 방향 확정 9.91~14.99× |

![M warm](phase6_M.png)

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

| 기준 | 비교 | 규모 | 쿼리 | 모드 | 기준 초 | 비교 초 | 비교/기준 | 판정 |
|---|---|---|---|---|---|---|---|---|
| `postgres/silver_day/heap` | `postgres/silver_day/heap/default` | M | q1_trending_repos | cold | 35.876 | 37.648 | 1.05× | 차이 없음 |
| `postgres/silver_day/heap` | `postgres/silver_day/heap/default` | M | q1_trending_repos | warm | 21.865 | 16.064 | 0.73× | 비교가 빠름 |
| `postgres/silver_day/heap` | `postgres/silver_day/heap/default` | M | q2_contributor_retention | cold | 28.367 | 30.793 | 1.09× | 비교가 느림 |
| `postgres/silver_day/heap` | `postgres/silver_day/heap/default` | M | q2_contributor_retention | warm | 11.284 | 8.335 | 0.74× | 비교가 빠름 |
| `postgres/silver_day/heap` | `postgres/silver_day/heap/default` | M | q3_language_trends | cold | 49.970 | 44.543 | 0.89× | 비교가 빠름 |
| `postgres/silver_day/heap` | `postgres/silver_day/heap/default` | M | q3_language_trends | warm | 30.382 | 30.356 | 1.00× | 차이 없음 |
| `postgres/silver_day/index` | `postgres/silver_day/index/default` | M | q1_trending_repos | cold | 211.461 | 245.855 | 1.16× | 비교가 느림 |
| `postgres/silver_day/index` | `postgres/silver_day/index/default` | M | q1_trending_repos | warm | 29.839 | 61.238 | 2.05× | 비교가 느림 |
| `postgres/silver_day/index` | `postgres/silver_day/index/default` | M | q2_contributor_retention | cold | 28.288 | 30.912 | 1.09× | 비교가 느림 |
| `postgres/silver_day/index` | `postgres/silver_day/index/default` | M | q2_contributor_retention | warm | 11.169 | 8.286 | 0.74× | 비교가 빠름 |
| `postgres/silver_day/index` | `postgres/silver_day/index/default` | M | q3_language_trends | cold | 48.028 | 45.436 | 0.95× | 비교가 빠름 |
| `postgres/silver_day/index` | `postgres/silver_day/index/default` | M | q3_language_trends | warm | 29.427 | 30.351 | 1.03× | 차이 없음 |

## DuckDB 로컬 사본 vs S3 직접 읽기 (네트워크 몫, ADR-011)

| 기준 | 비교 | 규모 | 쿼리 | 모드 | 기준 초 | 비교 초 | 비교/기준 | 판정 | 네트워크 몫 |
|---|---|---|---|---|---|---|---|---|---|
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q1_trending_repos | cold | 0.985 | 1.400 | 1.42× | 비교가 느림 | 30% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q1_trending_repos | warm | 0.794 | 1.271 | 1.60× | 비교가 느림 | 38% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q2_contributor_retention | cold | 0.444 | 0.740 | 1.67× | 비교가 느림 | 40% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q2_contributor_retention | warm | 0.298 | 0.633 | 2.12× | 비교가 느림 | 53% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q3_language_trends | cold | 1.200 | 1.800 | 1.50× | 비교가 느림 | 33% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q3_language_trends | warm | 0.919 | 1.748 | 1.90× | 비교가 느림 | 47% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q4_label_usage | cold | 0.058 | 0.238 | 4.10× | 비교가 느림 | 76% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q4_label_usage | warm | 0.006 | 0.183 | 30.50× | 비교가 느림 | 97% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q5_one_day | cold | 0.613 | 1.093 | 1.78× | 비교가 느림 | 44% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q5_one_day | warm | 0.432 | 0.964 | 2.23× | 비교가 느림 | 55% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q6_one_repo | cold | 0.269 | 0.655 | 2.43× | 비교가 느림 | 59% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q6_one_repo | warm | 0.100 | 0.577 | 5.77× | 비교가 느림 | 83% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q7a_all_columns | cold | 1.143 | 2.141 | 1.87× | 비교가 느림 | 47% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q7a_all_columns | warm | 0.667 | 2.128 | 3.19× | 비교가 느림 | 69% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q7b_two_columns | cold | 0.123 | 0.433 | 3.52× | 비교가 느림 | 72% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | S | q7b_two_columns | warm | 0.057 | 0.377 | 6.61× | 비교가 느림 | 85% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q1_trending_repos | cold | 3.337 | 4.419 | 1.32× | 비교가 느림 | 24% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q1_trending_repos | warm | 3.050 | 4.223 | 1.38× | 비교가 느림 | 28% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q2_contributor_retention | cold | 1.235 | 1.861 | 1.51× | 비교가 느림 | 34% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q2_contributor_retention | warm | 1.072 | 1.754 | 1.64× | 비교가 느림 | 39% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q3_language_trends | cold | 3.080 | 4.474 | 1.45× | 비교가 느림 | 31% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q3_language_trends | warm | 2.760 | 4.339 | 1.57× | 비교가 느림 | 36% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q4_label_usage | cold | 0.064 | 0.354 | 5.53× | 비교가 느림 | 82% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q4_label_usage | warm | 0.010 | 0.343 | 34.30× | 비교가 느림 | 97% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q5_one_day | cold | 0.608 | 1.098 | 1.81× | 비교가 느림 | 45% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q5_one_day | warm | 0.436 | 0.980 | 2.25× | 비교가 느림 | 56% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q6_one_repo | cold | 1.137 | 1.584 | 1.39× | 비교가 느림 | 28% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q6_one_repo | warm | 0.305 | 1.399 | 4.59× | 비교가 느림 | 78% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q7a_all_columns | cold | 5.558 | 4.910 | 0.88× | 비교가 빠름 | 0% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q7a_all_columns | warm | 1.920 | 4.926 | 2.57× | 비교가 느림 | 61% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q7b_two_columns | cold | 0.697 | 1.003 | 1.44× | 비교가 느림 | 31% |
| `duckdb/silver_day` | `duckdb/silver_day/s3` | M | q7b_two_columns | warm | 0.174 | 0.841 | 4.83× | 비교가 느림 | 79% |

## 손익분기: 계속 켜 둔 EC2 vs Athena (웜, 쿼리 하나만 반복한다고 볼 때)

- EC2 고정 비용 = 인스턴스 $0.2016/시간 + gp3 50GB ($0.08/GB·월) = **$0.2071/시간, 월 $151** (On-Demand, 할인 없음, 2026-12-06 조회, `bench/config/breakeven.toml`)
- 손익분기 = EC2 시간당 고정 비용 / Athena 쿼리당 비용. 한 시간에 이보다 많이 돌리면 EC2가 싸다.
- 처리 한도 = 3600초 / 그 엔진의 웜 중앙값 (한 번에 하나씩. 동시 실행은 재지 않았다). **닿음** = 처리 한도가 손익분기 이상이라 EC2 한 대로 손익분기를 넘길 수 있다.
- 불안정 표시는 처리 한도(실행 시간)에만 걸린다. Athena 쿼리당 비용은 스캔 바이트로 정해져 회차마다 같다.
- 빠진 것: S3 저장 비용(두 방식 모두 같음), 사본을 받는 시간, EC2 운영 인력, Athena 동시 실행 한도.

| 규모 | 쿼리 | EC2 엔진 | Athena 쿼리당 | 손익분기 (쿼리/시간) | 하루로 | 처리 한도 (쿼리/시간) | 닿음 |
|---|---|---|---|---|---|---|---|
| S | q1_trending_repos | `duckdb/silver_day` | $0.000153 | 1,357 | 32,570 | 4,534 | 예 **불안정** |
| S | q2_contributor_retention | `duckdb/silver_day` | $0.000091 | 2,286 | 54,855 | 12,081 | 예 |
| S | q3_language_trends | `duckdb/silver_day` | $0.000291 | 712 | 17,086 | 3,917 | 예 **불안정** |
| S | q4_label_usage | `duckdb/silver_day` | $0.000048 | 4,343 | 104,235 | 600,000 | 예 |
| S | q5_one_day | `duckdb/silver_day` | $0.000124 | 1,670 | 40,086 | 8,333 | 예 **불안정** |
| S | q6_one_repo | `duckdb/silver_day` | $0.000153 | 1,357 | 32,570 | 36,000 | 예 |
| S | q7a_all_columns | `duckdb/silver_day` | $0.000534 | 388 | 9,306 | 5,397 | 예 **불안정** |
| S | q7b_two_columns | `duckdb/silver_day` | $0.000067 | 3,102 | 74,444 | 63,158 | 예 |
| M | q1_trending_repos | `duckdb/silver_day` | $0.001044 | 198 | 4,759 | 1,180 | 예 **불안정** |
| M | q1_trending_repos | `postgres/silver_day/heap` | $0.001044 | 198 | 4,759 | 165 | 아니오 **불안정** |
| M | q1_trending_repos | `postgres/silver_day/index` | $0.001044 | 198 | 4,759 | 121 | 아니오 **불안정** |
| M | q2_contributor_retention | `duckdb/silver_day` | $0.000615 | 337 | 8,080 | 3,358 | 예 **불안정** |
| M | q2_contributor_retention | `postgres/silver_day/heap` | $0.000615 | 337 | 8,080 | 319 | 아니오 **불안정** |
| M | q2_contributor_retention | `postgres/silver_day/index` | $0.000615 | 337 | 8,080 | 322 | 아니오 **불안정** |
| M | q3_language_trends | `duckdb/silver_day` | $0.001945 | 106 | 2,555 | 1,304 | 예 **불안정** |
| M | q3_language_trends | `postgres/silver_day/heap` | $0.001945 | 106 | 2,555 | 118 | 예 **불안정** |
| M | q3_language_trends | `postgres/silver_day/index` | $0.001945 | 106 | 2,555 | 122 | 예 **불안정** |
| M | q4_label_usage | `duckdb/silver_day` | $0.000048 | 4,343 | 104,235 | 360,000 | 예 |
| M | q5_one_day | `duckdb/silver_day` | $0.000124 | 1,670 | 40,086 | 8,257 | 예 **불안정** |
| M | q6_one_repo | `duckdb/silver_day` | $0.001044 | 198 | 4,759 | 11,803 | 예 **불안정** |
| M | q7a_all_columns | `duckdb/silver_day` | $0.003619 | 57 | 1,373 | 1,875 | 예 **불안정** |
| M | q7b_two_columns | `duckdb/silver_day` | $0.000439 | 472 | 11,329 | 20,690 | 예 **불안정** |

## PostgreSQL 적재·인덱스 (CLAUDE.md §5-12)

| 규모 | PG 레이아웃 | 단계 | 대상 | 행 | 시간 (초) | 크기 (바이트) |
|---|---|---|---|---|---|---|
| M | heap | load | silver_events | 27,849,189 | 101.2 (CSV 19.9 + COPY 72.3 + VACUUM 9.0) | 3,283,640,320 |
| M | heap | load | silver_pr_labels | 29,638 | 0.4 (CSV 0.0 + COPY 0.2 + VACUUM 0.2) | 3,842,048 |
| M | index | index | silver_events_brin_created_at |  | 2.9 | 122,880 |
| M | index | index | silver_events_btree_repo_id |  | 12.6 | 245,809,152 |
| M | index | load | silver_events | 27,849,189 | 96.1 (CSV 23.1 + COPY 66.3 + VACUUM 6.7) | 3,283,640,320 |
| M | index | load | silver_pr_labels | 29,638 | 0.2 (CSV 0.1 + COPY 0.1 + VACUUM 0.1) | 3,842,048 |

PG 실행 계획 (EXPLAIN ANALYZE, BUFFERS, SETTINGS): `explain_pg_q1_silver_day_m_heap_default_20261205T060228Z.txt`, `explain_pg_q1_silver_day_m_heap_default_20261206T055616Z.txt`, `explain_pg_q1_silver_day_m_heap_tuned_20261205T060250Z.txt`, `explain_pg_q1_silver_day_m_heap_tuned_20261206T055931Z.txt`, `explain_pg_q1_silver_day_m_index_default_20261206T055658Z.txt`, `explain_pg_q1_silver_day_m_index_tuned_20261205T060316Z.txt`, `explain_pg_q1_silver_day_m_index_tuned_20261206T055956Z.txt`, `explain_pg_q2_silver_day_m_heap_default_20261206T055805Z.txt`, `explain_pg_q2_silver_day_m_heap_tuned_20261206T060033Z.txt`, `explain_pg_q2_silver_day_m_index_default_20261206T055814Z.txt`, `explain_pg_q2_silver_day_m_index_tuned_20261206T060047Z.txt`, `explain_pg_q3_silver_day_m_heap_default_20261206T055824Z.txt`, `explain_pg_q3_silver_day_m_heap_tuned_20261206T060101Z.txt`, `explain_pg_q3_silver_day_m_index_default_20261206T055857Z.txt`, `explain_pg_q3_silver_day_m_index_tuned_20261206T060133Z.txt`

