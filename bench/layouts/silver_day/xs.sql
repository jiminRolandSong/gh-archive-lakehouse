-- 벤치마크 고정 테이블: 레이아웃 silver_day, 규모 XS = 07-22 14시 (created_at 기준 1시간) (ADR-016, ADR-029)
-- 매일 작업의 silver(gh_archive_silver)에서 XS 구간만 복사한다. 칸·파티션·압축은 silver와 같다
-- (day(created_at) 파티션, 정렬 없음, Parquet zstd). 만든 뒤에는 INSERT·DELETE·OPTIMIZE를 하지 않는다.
-- 실행: Athena 콘솔, workgroup gh-archive. 문을 하나씩 선택해서 순서대로 실행한다 (README.md).
-- <LAKE_BUCKET>은 terraform -chdir=infra/terraform/main output -raw lake_bucket 값으로 바꾼다.

-- 1/6 silver_events 복사
create table gh_archive_bench_silver_day_xs.silver_events
with (
    table_type = 'ICEBERG',
    is_external = false,
    location = 's3://<LAKE_BUCKET>/bench/silver_day_xs/silver_events/',
    partitioning = array['day(created_at)'],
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
from gh_archive_silver.silver_events
where
    created_at >= timestamp '2026-07-22 14:00:00'
    and created_at < timestamp '2026-07-22 15:00:00';

-- 2/6 silver_pr_labels 복사
create table gh_archive_bench_silver_day_xs.silver_pr_labels
with (
    table_type = 'ICEBERG',
    is_external = false,
    location = 's3://<LAKE_BUCKET>/bench/silver_day_xs/silver_pr_labels/',
    partitioning = array['day(created_at)'],
    format = 'PARQUET',
    write_compression = 'ZSTD'
) as
select
    event_id,
    created_at,
    repo_id,
    repo_name,
    actor_id,
    pr_number,
    label_name,
    label_color
from gh_archive_silver.silver_pr_labels
where
    created_at >= timestamp '2026-07-22 14:00:00'
    and created_at < timestamp '2026-07-22 15:00:00';

-- 3/6 파티션당 파일 수 확인. 매일 작업의 silver처럼 날짜 파티션마다 데이터 파일이 1개여야 한다.
-- Athena의 $files에는 partition 칸이 없어서, 파일 경로의 created_at_day=YYYY-MM-DD로 날짜를 꺼낸다.
-- day가 비어 있으면 경로 모양이 다른 것이므로 file_path를 직접 확인한다.
-- 기대: 파티션 1개 (2026-07-22). 파일이 2개 이상인 파티션이 있으면 4/6을 실행한다. 모두 1개면 4/6은 건너뛴다.
select
    'silver_events' as table_name,
    regexp_extract(file_path, 'created_at_day=([0-9-]+)', 1) as day,
    count(*) as data_files,
    sum(record_count) as records,
    sum(file_size_in_bytes) as bytes
from gh_archive_bench_silver_day_xs."silver_events$files"
group by regexp_extract(file_path, 'created_at_day=([0-9-]+)', 1)
union all
select
    'silver_pr_labels' as table_name,
    regexp_extract(file_path, 'created_at_day=([0-9-]+)', 1) as day,
    count(*) as data_files,
    sum(record_count) as records,
    sum(file_size_in_bytes) as bytes
from gh_archive_bench_silver_day_xs."silver_pr_labels$files"
group by regexp_extract(file_path, 'created_at_day=([0-9-]+)', 1);

-- 4/6 (3/6에서 파일이 여러 개인 파티션이 있을 때만) 파티션별로 파일을 하나로 합친다. 3/6을 다시 실행한다.
optimize gh_archive_bench_silver_day_xs.silver_events rewrite data using bin_pack;
optimize gh_archive_bench_silver_day_xs.silver_pr_labels rewrite data using bin_pack;

-- 5/6 행 수가 원본 silver의 같은 구간과 같은지. 네 값이 두 쌍씩 같아야 한다.
select
    (select count(*) from gh_archive_bench_silver_day_xs.silver_events) as bench_events,
    (
        select count(*) from gh_archive_silver.silver_events
        where
            created_at >= timestamp '2026-07-22 14:00:00'
            and created_at < timestamp '2026-07-22 15:00:00'
    ) as silver_events,
    (select count(*) from gh_archive_bench_silver_day_xs.silver_pr_labels) as bench_labels,
    (
        select count(*) from gh_archive_silver.silver_pr_labels
        where
            created_at >= timestamp '2026-07-22 14:00:00'
            and created_at < timestamp '2026-07-22 15:00:00'
    ) as silver_labels;

-- 6/6 현재 스냅샷 ID. README.md의 표에 적는다. 실행기는 측정할 때 이 값을 결과 행마다 다시 읽어 기록한다.
select 'silver_events' as table_name, snapshot_id, committed_at, operation
from gh_archive_bench_silver_day_xs."silver_events$snapshots"
union all
select 'silver_pr_labels' as table_name, snapshot_id, committed_at, operation
from gh_archive_bench_silver_day_xs."silver_pr_labels$snapshots"
order by table_name, committed_at;
