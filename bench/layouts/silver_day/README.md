# 레이아웃 `silver_day`: 규모별 벤치마크 고정 테이블 (ADR-029)

매일 작업의 silver와 같은 저장 방식(`day(created_at)` 파티션, 정렬 없음, Parquet zstd, 파티션당 파일 1개)으로
XS·S·M·L 구간만 복사한 Iceberg 테이블이다. 엔진 비교(6단계)와 5단계 레이아웃 실험의 기준 테이블이다.

| 규모 | 구간 (UTC, ADR-016) | Glue 데이터베이스 | SQL |
|---|---|---|---|
| XS | 2026-07-22 14:00~15:00 | `gh_archive_bench_silver_day_xs` | `xs.sql` |
| S | 2026-07-22 | `gh_archive_bench_silver_day_s` | `s.sql` |
| M | 2026-07-20 ~ 07-26 | `gh_archive_bench_silver_day_m` | `m.sql` |
| L | 2026-07-01 ~ 07-30 | `gh_archive_bench_silver_day_l` | `l.sql` |

- 데이터베이스마다 테이블 이름은 같다: `silver_events`, `silver_pr_labels`. 벤치마크 SQL은 이 이름만 쓰고,
  실행기가 데이터베이스(Athena)·뷰(DuckDB)·스키마(PostgreSQL)를 골라 규모와 레이아웃을 정한다.
- 데이터 위치: `s3://<LAKE_BUCKET>/bench/silver_day_<규모>/<테이블>/`
- L은 2차 범위다 (ADR-015·033). 원본 silver에는 07-01~30이 하루도 빠짐없이 파일 1개씩 있고 합계는 약 3.5GB다 (2026-12-25 S3 목록으로 확인).

## 만드는 순서 (사람이 한 번 실행)

1. `terraform -chdir=infra/terraform/main apply`로 Glue 데이터베이스 3개를 만든다 (`bench_glue_databases` 출력으로 확인).
2. Athena 콘솔(workgroup `gh-archive`)에서 `xs.sql` → `s.sql` → `m.sql` 순서로, 파일 안의 문을 하나씩 선택해 실행한다.
   `<LAKE_BUCKET>`은 `terraform -chdir=infra/terraform/main output -raw lake_bucket` 값으로 바꾼다.
   - 1/6·2/6 복사 → 3/6 파티션당 파일 수 → (파일이 여러 개면) 4/6 합치기 → 3/6 다시 → 5/6 행 수 → 6/6 스냅샷 ID
3. 아래 표를 채운다.

비용: 원본 silver에서 S·M 구간(약 0.6GB)을 몇 번 읽는다. 전부 합쳐 1센트 안팎. L은 약 3.5GB를 한 번 읽어 약 2센트.

## 규칙

- **만든 뒤에는 바꾸지 않는다.** INSERT·DELETE·OPTIMIZE·VACUUM을 하지 않는다. 결과 행의 스냅샷 ID가 같은 데이터를 읽었다는 증거다.
- 다시 만들어야 하면(원본 silver 수정 등) 테이블을 지우고 이 SQL로 다시 만든 뒤, 아래 표에 새 줄을 추가한다 (예전 줄은 지우지 않는다).
  새 스냅샷 ID로 잰 결과와 예전 결과를 섞어 비교하지 않는다.
- 매일 작업은 이 데이터베이스를 읽거나 쓰지 않는다 (권한도 없다). 매일 VACUUM 대상도 아니다.

## 만든 기록

| 만든 날 (UTC) | 규모 | 테이블 | 행 수 | 파티션 / 데이터 파일 | 데이터 파일 크기 (바이트) | 스냅샷 ID |
|---|---|---|---|---|---|---|
| 2026-11-29 | XS | `silver_events` | 165,773 | 1 / 1 | 3,367,848 | `3908959334800546132` |
| 2026-11-29 | XS | `silver_pr_labels` | 119 | 1 / 1 | 4,998 | `1217908866138879683` |
| 2026-11-29 | S | `silver_events` | 3,927,554 | 1 / 1 | 116,619,841 | `9013890508286781586` |
| 2026-11-29 | S | `silver_pr_labels` | 4,542 | 1 / 1 | 104,621 | `2262080007145412587` |
| 2026-11-29 | M | `silver_events` | 27,849,189 | 7 / 7 | 794,883,518 | `1593588239951527266` |
| 2026-11-29 | M | `silver_pr_labels` | 29,638 | 7 / 7 | 693,021 | `2635039960876848086` |

- 세 규모 모두 행 수가 원본 silver의 같은 구간과 같았다 (5/6). 모든 파티션이 데이터 파일 1개라 OPTIMIZE(4/6)는 실행하지 않았다.
- M silver_events는 1단계 스파이크의 M과 행 수가 같다 (27,849,189, 중복 제거 후).
- 크기 메모: Athena가 쓴 M silver_events는 약 795MB로, 스파이크에서 DuckDB가 쓴 Parquet(544.6MB)보다 크다. 같은 데이터·같은 zstd라도 쓰는 엔진에 따라 파일 크기가 다르다 (원인은 확인 전).
  S의 07-22 파일(116,619,841)과 M의 07-22 파일(116,636,391)도 행 수는 같고 크기가 조금 다르다.
