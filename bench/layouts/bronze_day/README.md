# 레이아웃 `bronze_day`: E5 bronze 고정 테이블 (ADR-031)

운영 bronze(`gh_archive_bronze.bronze_events`)에서 규모 구간만 복사한 Iceberg 테이블이다. 칸·파티션·압축은 bronze와 같다
(`payload`·`actor`·`repo`는 JSON 문자열, `day(created_at)` 파티션, 정렬 없음, Parquet zstd, 파티션당 파일 1개).
실험 E5(JSON 파싱 vs 타입 칸)에서 bronze용 Q4(`bench/queries/e5/`)를 `silver_day`의 v1 Q4와 비교한다.

| 규모 | 구간 (UTC, ADR-016) | Glue 데이터베이스 | SQL |
|---|---|---|---|
| XS | 2026-07-22 14:00~15:00 | `gh_archive_bench_bronze_day_xs` | `xs.sql` |
| S | 2026-07-22 | `gh_archive_bench_bronze_day_s` | `s.sql` |
| M | 2026-07-20 ~ 07-26 | `gh_archive_bench_bronze_day_m` | `m.sql` |

- 담는 테이블은 `bronze_events` 하나다.
- **벤치마크는 DuckDB 로컬 사본으로만 한다.** Athena로 이 테이블을 벤치마크하지 않는다 (CLAUDE.md §6, ADR-004). Athena는 만들 때 한 번만 읽는다.
- 행 수는 `silver_day`보다 조금 많다. 중복 제거는 silver에서 하기 때문이다 (스파이크 M: 27,849,201 vs 27,849,189). E5 측정이 유효한지는 행 수가 아니라 Q4 결과 해시로 본다 (ADR-031 결정 2).
- 데이터 위치: `s3://<LAKE_BUCKET>/bench/bronze_day_<규모>/bronze_events/`

## 만드는 순서 (사람이 한 번 실행)

> 한 번에: `python bench/make_layout_tables.py --layouts bronze_day --scales xs s m --allow-cloud` 가 아래 2번을 SQL 파일 순서대로 실행하고 결과를 `data/layout_records/`에 남긴다 (버킷 이름은 Glue에서 읽는다). 콘솔에서 하나씩 하려면 아래대로.

1. `terraform -chdir=infra/terraform/main apply`로 Glue 데이터베이스를 만든다.
2. Athena 콘솔(workgroup `gh-archive`)에서 `xs.sql` → `s.sql` → `m.sql`의 문을 하나씩 실행한다. `<LAKE_BUCKET>`은 `terraform -chdir=infra/terraform/main output -raw lake_bucket` 값.
   - 1/5 복사 → 2/5 파티션당 파일 수 → (파일이 여러 개면) 3/5 합치기 → 2/5 다시 → 4/5 행 수 → 5/5 스냅샷 ID
3. 아래 표를 채운다.

비용(추정): bronze S·M 구간(약 2.8GB)을 복사와 행 수 확인에서 읽는다. 합쳐서 약 $0.03 안팎. workgroup 쿼리당 상한(10GB) 안이다.

## 규칙
- 만든 뒤에는 바꾸지 않는다 (INSERT·DELETE·OPTIMIZE·VACUUM 없음, 3/5 합치기는 만드는 중에만). 다시 만들면 표에 새 줄을 추가한다 (ADR-029).

## 만든 기록

| 만든 날 (UTC) | 규모 | 테이블 | 행 수 | 파티션 / 데이터 파일 | 데이터 파일 크기 (바이트) | 스냅샷 ID |
|---|---|---|---|---|---|---|
| 2026-12-06 | XS | `bronze_events` | 165,773 | 1 / 1 | 17,108,430 | `7372772480401831508` |
| 2026-12-06 | S | `bronze_events` | 3,927,554 | 1 / 1 | 434,134,123 | `4211374447921603420` |
| 2026-12-06 | M | `bronze_events` | 27,849,201 | 7 / 7 | 3,033,526,128 | `4933079315653187832` |

- `bench/make_layout_tables.py`로 만들었다 (기록: 노트북 `data/layout_records/`, git 밖). 모든 파티션이 데이터 파일 1개라 OPTIMIZE(3/5)는 실행되지 않았다. 행 수가 운영 bronze의 같은 구간과 같았다 (4/5).
- M 행 수 27,849,201은 `silver_day` M(27,849,189)보다 12개 많다. 스파이크와 같고, silver의 중복 제거 때문이다 (정상).
- 크기: M 3.03GB로 스파이크에서 DuckDB가 쓴 bronze M(2,430.7MB)보다 크다. `silver_day`와 같은 경향(Athena가 쓴 파일이 더 큼)이다.
- 만들 때 스캔: XS 408MB, S 411MB, M 2,876MB (CTAS가 운영 bronze의 날짜 파티션을 통째로 읽음).
