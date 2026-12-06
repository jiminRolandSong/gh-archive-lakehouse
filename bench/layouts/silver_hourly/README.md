# 레이아웃 `silver_hourly`: E2 시간마다 쓴 작은 파일 (ADR-031)

`silver_day`와 같은 칸·파티션(`day(created_at)`)·압축의 빈 테이블에, `silver_day`에서 **1시간 구간씩 INSERT**해서 채운 Iceberg 테이블이다.
매시 들어온 데이터를 쓰고 컴팩션하기 전의 모양이다. 실험 E2(작은 파일 vs 파티션당 파일 1개)에서 Q1~Q3를 `silver_day`와 비교한다. DuckDB(로컬 사본)에서 잰다.

| 규모 | 원본 | Glue 데이터베이스 | INSERT 횟수 | SQL |
|---|---|---|---|---|
| XS | `gh_archive_bench_silver_day_xs` | `gh_archive_bench_silver_hourly_xs` | 1 | `xs.sql`, `insert_xs.sql` |
| S | `gh_archive_bench_silver_day_s` | `gh_archive_bench_silver_hourly_s` | 24 | `s.sql`, `insert_s.sql` |
| M | `gh_archive_bench_silver_day_m` | `gh_archive_bench_silver_hourly_m` | 168 | `m.sql`, `insert_m.sql` |

- 담는 테이블은 `silver_events` 하나다 (Q1~Q3가 읽는 테이블만, ADR-031 결정 1).
- Athena가 INSERT 한 번에 파일을 여러 개 쓸 수 있어서, 실제 파일 수는 `$files`로 세서 기록한다.
- INSERT마다 스냅샷이 하나씩 생긴다. 표에는 마지막 스냅샷 ID를 적는다.
- XS는 1시간이라 INSERT 1번, `silver_day`와 모양이 같다 (노트북 개발용).
- 데이터 위치: `s3://<LAKE_BUCKET>/bench/silver_hourly_<규모>/silver_events/`

## 만드는 순서 (사람이 한 번 실행)

> 한 번에: `python bench/make_layout_tables.py --layouts silver_hourly --scales xs s m --allow-cloud` 가 아래 2번을 SQL 파일 순서대로 실행하고 결과를 `data/layout_records/`에 남긴다 (버킷 이름은 Glue에서 읽는다). 콘솔에서 하나씩 하려면 아래대로.

1. `terraform -chdir=infra/terraform/main apply`로 Glue 데이터베이스를 만든다.
2. `silver_day`의 같은 규모가 먼저 있어야 한다. 규모마다:
   1. Athena 콘솔(workgroup `gh-archive`)에서 `<규모>.sql`의 1/4(빈 테이블)를 실행한다. `<LAKE_BUCKET>`은 `terraform -chdir=infra/terraform/main output -raw lake_bucket` 값.
   2. 터미널에서 `python bench/insert_hourly.py --scale <규모> --allow-cloud` (빈 테이블이 아니면 멈춘다).
   3. 콘솔에서 2/4 파일 수 → 3/4 행 수 → 4/4 스냅샷 수·마지막 스냅샷 ID.
3. 아래 표를 채운다.

비용(추정): INSERT마다 `silver_day`의 하루 파티션(약 113MB)을 읽을 수 있어 M은 최대 약 19GB ≈ $0.10, S는 약 $0.01. 스크립트가 실제 스캔 합계를 출력한다.

### 중간에 실패하면
INSERT는 하나씩 원자적으로 반영되지만, 실패한 지점에서 이어 붙이면 구간이 빠지거나 겹치기 쉽다. 처음부터 다시 한다:
`drop table gh_archive_bench_silver_hourly_<규모>.silver_events` → S3 `bench/silver_hourly_<규모>/silver_events/` 비우기 → 1/4부터.

## 규칙
- OPTIMIZE·VACUUM을 하지 않는다. 작은 파일이 실험 대상이다. 그 밖에도 만든 뒤에는 바꾸지 않는다 (ADR-029).

## 만든 기록

| 만든 날 (UTC) | 규모 | 테이블 | 행 수 | 파티션 / 데이터 파일 | 데이터 파일 크기 합 (바이트) | 가장 작은 / 큰 파일 (바이트) | 스냅샷 수 | 마지막 스냅샷 ID |
|---|---|---|---|---|---|---|---|---|
| 2026-12-06 | XS | `silver_events` | 165,773 | 1 / 1 | 3,359,693 | 3,359,693 / 3,359,693 | 1 | `2854949707099192038` |
| 2026-12-06 | S | `silver_events` | 3,927,554 | 1 / 24 | 84,046,524 | 2,899,679 / 4,376,505 | 24 | `2053274678128662540` |
| 2026-12-06 | M | `silver_events` | 27,849,189 | 7 / 168 | 579,048,508 | 2,721,814 / 4,393,995 | 168 | `4045527257703416960` |

- XS는 콘솔 + `insert_hourly.py`, S·M은 `bench/make_layout_tables.py`로 만들었다 (기록: 노트북 `data/layout_records/`, git 밖). 행 수가 `silver_day`와 같았다 (3/4).
- INSERT 한 번에 파일 1개씩 써서, 파티션마다 데이터 파일 24개(시간마다 1개)가 됐다. 스냅샷 수도 INSERT 횟수와 같다.
- INSERT 스캔: S 2,675MB(24번), M 18,237MB(168번) ≈ $0.09. INSERT 한 번이 `silver_day`의 하루 파일 거의 전체(약 109~111MB)를 읽었다. 1시간 조건으로 파일 안의 행 그룹을 거의 건너뛰지 못했다는 뜻이다 (`silver_day` 파일 안에서 행이 시간순으로 모여 있지 않은 것으로 추정, DuckDB 행 그룹 기록으로 확인 예정).
- **예상과 다른 점**: 작은 파일 쪽이 오히려 **더 작다**. S 84.0MB vs `silver_day` S 116.6MB (약 28% 작음), M 579MB vs 795MB. 같은 행·같은 zstd다. 1시간씩 나눠 쓰면 파일마다 `created_at`·`event_id` 값의 범위가 좁아져 압축이 잘 됐을 가능성이 있다 (추정, 확인 전). E2 결과에서 "파일 수가 많다"와 "전체 바이트가 적다"가 함께 작용하므로 원인 분석에 반드시 함께 적는다.
