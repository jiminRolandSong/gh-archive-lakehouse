-- 레이아웃 실험 E5 고정 테이블: bronze_day, 규모 XS = 07-22 14시 (1시간) (ADR-031)
-- 운영 bronze(gh_archive_bronze)에서 XS 구간만 복사한다. 칸·파티션·압축은 bronze와 같다
-- (payload는 JSON 문자열, day(created_at) 파티션, 정렬 없음, Parquet zstd). silver_day처럼 파티션당 파일 1개로 맞춘다.
-- 벤치마크는 DuckDB 로컬 사본으로만 한다. Athena로 이 테이블을 벤치마크하지 않는다 (CLAUDE.md §6).
-- 만든 뒤에는 INSERT·DELETE·OPTIMIZE·VACUUM을 하지 않는다 (3/5 합치기는 만드는 중에만).
-- 실행: Athena 콘솔, workgroup gh-archive. 문을 하나씩 선택해서 순서대로 실행한다 (README.md).
-- <LAKE_BUCKET>은 terraform -chdir=infra/terraform/main output -raw lake_bucket 값으로 바꾼다.

-- 1/5 bronze_events 복사
create table gh_archive_bench_bronze_day_xs.bronze_events
with (
    table_type = 'ICEBERG',
    is_external = false,
    location = 's3://<LAKE_BUCKET>/bench/bronze_day_xs/bronze_events/',
    partitioning = array['day(created_at)'],
    format = 'PARQUET',
    write_compression = 'ZSTD'
) as
select
    event_id,
    event_type,
    created_at,
    actor,
    repo,
    payload
from gh_archive_bronze.bronze_events
where
    created_at >= timestamp '2026-07-22 14:00:00'
    and created_at < timestamp '2026-07-22 15:00:00';

-- 2/5 파티션당 파일 수 확인. 기대: 파티션 1개, 파티션마다 데이터 파일 1개.
-- 파일이 2개 이상인 파티션이 있으면 3/5를 실행한다. 모두 1개면 3/5는 건너뛴다.
select
    regexp_extract(file_path, 'created_at_day=([0-9-]+)', 1) as day,
    count(*) as data_files,
    sum(record_count) as records,
    sum(file_size_in_bytes) as bytes
from gh_archive_bench_bronze_day_xs."bronze_events$files"
group by regexp_extract(file_path, 'created_at_day=([0-9-]+)', 1);

-- 3/5 (2/5에서 파일이 여러 개인 파티션이 있을 때만) 파티션별로 파일을 하나로 합친다. 2/5를 다시 실행한다.
optimize gh_archive_bench_bronze_day_xs.bronze_events rewrite data using bin_pack;

-- 4/5 행 수가 운영 bronze의 같은 구간과 같은지. 두 값이 같아야 한다.
-- silver_day보다 조금 많은 것은 정상이다 (중복 제거는 silver에서 한다).
select
    (select count(*) from gh_archive_bench_bronze_day_xs.bronze_events) as bench_events,
    (
        select count(*) from gh_archive_bronze.bronze_events
        where
            created_at >= timestamp '2026-07-22 14:00:00'
            and created_at < timestamp '2026-07-22 15:00:00'
    ) as bronze_events;

-- 5/5 현재 스냅샷 ID. README.md의 표에 적는다.
select snapshot_id, committed_at, operation
from gh_archive_bench_bronze_day_xs."bronze_events$snapshots"
order by committed_at;
