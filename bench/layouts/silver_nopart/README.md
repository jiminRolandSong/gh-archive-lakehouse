# 레이아웃 `silver_nopart`: E1 파티션 없음 (ADR-031)

고정 테이블 `silver_day`에서 **파티션만 빼고** 복사한 Iceberg 테이블이다. 칸·압축(Parquet zstd)·정렬 없음은 같다.
실험 E1(파티션 있음/없음)에서 Q5(특정 하루)를 `silver_day`와 비교한다. DuckDB(로컬 사본)와 Athena에서 잰다.

| 규모 | 원본 | Glue 데이터베이스 | SQL |
|---|---|---|---|
| XS | `gh_archive_bench_silver_day_xs` | `gh_archive_bench_silver_nopart_xs` | `xs.sql` |
| S | `gh_archive_bench_silver_day_s` | `gh_archive_bench_silver_nopart_s` | `s.sql` |
| M | `gh_archive_bench_silver_day_m` | `gh_archive_bench_silver_nopart_m` | `m.sql` |

- 담는 테이블은 `silver_events` 하나다 (Q5가 읽는 테이블만, ADR-031 결정 1).
- 파일 수·크기는 Athena가 쓰는 대로 두고 기록한다. OPTIMIZE로 맞추지 않는다. `silver_day`와 파일 수가 다르면 원인 분석에서 "파티션"과 "파일 수" 효과를 나눠 설명한다.
- S는 07-22 하루뿐이라 `silver_day`에서도 건너뛸 파티션이 없다. 차이 없음이 기준선이고 차이는 M에서 본다.
- 데이터 위치: `s3://<LAKE_BUCKET>/bench/silver_nopart_<규모>/silver_events/`

## 만드는 순서 (사람이 한 번 실행)

> 한 번에: `python bench/make_layout_tables.py --layouts silver_nopart --scales xs s m --allow-cloud` 가 아래 2번을 SQL 파일 순서대로 실행하고 결과를 `data/layout_records/`에 남긴다 (버킷 이름은 Glue에서 읽는다). 콘솔에서 하나씩 하려면 아래대로.

1. `terraform -chdir=infra/terraform/main apply`로 Glue 데이터베이스를 만든다 (`bench_glue_databases` 출력으로 확인).
2. `silver_day`의 같은 규모가 먼저 있어야 한다. Athena 콘솔(workgroup `gh-archive`)에서 `xs.sql` → `s.sql` → `m.sql`의 문을 하나씩 실행한다.
   `<LAKE_BUCKET>`은 `terraform -chdir=infra/terraform/main output -raw lake_bucket` 값으로 바꾼다.
   - 1/4 복사 → 2/4 파일 수·크기 → 3/4 행 수 → 4/4 스냅샷 ID
3. 아래 표를 채운다.

비용: `silver_day` S·M(약 0.9GB)을 몇 번 읽는다. 1센트 미만.

## 규칙
- 만든 뒤에는 바꾸지 않는다 (INSERT·DELETE·OPTIMIZE·VACUUM 없음). 다시 만들면 표에 새 줄을 추가하고 예전 결과와 섞어 비교하지 않는다 (ADR-029).

## 만든 기록

| 만든 날 (UTC) | 규모 | 테이블 | 행 수 | 데이터 파일 | 데이터 파일 크기 합 (바이트) | 가장 작은 / 큰 파일 (바이트) | 스냅샷 ID |
|---|---|---|---|---|---|---|---|
