-- 레이아웃 실험 E1 변형 테이블: silver_nopart, 규모 XS = 07-22 14시 (1시간) (ADR-031)
-- 고정 테이블 silver_day_xs에서 파티션만 빼고 복사한다. 칸·압축은 같다 (정렬 없음, Parquet zstd).
-- 파일 수·크기는 Athena가 쓰는 대로 두고 2/4에서 기록한다 (OPTIMIZE 하지 않는다, ADR-031 결정 1).
-- 만든 뒤에는 INSERT·DELETE·OPTIMIZE·VACUUM을 하지 않는다.
-- 실행: Athena 콘솔, workgroup gh-archive. 문을 하나씩 선택해서 순서대로 실행한다 (README.md).
-- <LAKE_BUCKET>은 terraform -chdir=infra/terraform/main output -raw lake_bucket 값으로 바꾼다.

-- 1/4 silver_events 복사 (partitioning 없음)
create table gh_archive_bench_silver_nopart_xs.silver_events
with (
    table_type = 'ICEBERG',
    is_external = false,
    location = 's3://<LAKE_BUCKET>/bench/silver_nopart_xs/silver_events/',
    format = 'PARQUET',
    write_compression = 'ZSTD'
) as
select
    event_id,
    event_type,
    created_at,
    actor_id,
    actor_login,
    repo_id,
    repo_name
from gh_archive_bench_silver_day_xs.silver_events;

-- 2/4 데이터 파일 수·크기. README.md의 표에 적는다.
-- 파일·행 그룹별 created_at 범위는 로컬 사본을 DuckDB로 읽어 따로 기록한다 (ADR-031 결정 3).
select
    count(*) as data_files,
    sum(record_count) as records,
    sum(file_size_in_bytes) as bytes,
    min(file_size_in_bytes) as min_file_bytes,
    max(file_size_in_bytes) as max_file_bytes
from gh_archive_bench_silver_nopart_xs."silver_events$files";

-- 3/4 행 수가 silver_day_xs와 같은지. 두 값이 같아야 한다.
select
    (select count(*) from gh_archive_bench_silver_nopart_xs.silver_events) as nopart_events,
    (select count(*) from gh_archive_bench_silver_day_xs.silver_events) as silver_day_events;

-- 4/4 현재 스냅샷 ID. README.md의 표에 적는다.
select snapshot_id, committed_at, operation
from gh_archive_bench_silver_nopart_xs."silver_events$snapshots"
order by committed_at;
