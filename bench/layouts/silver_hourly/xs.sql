-- 레이아웃 실험 E2 변형 테이블: silver_hourly, 규모 XS = 07-22 14시 (1시간) (ADR-031)
-- silver_day와 같은 칸·파티션(day(created_at))·압축의 빈 테이블을 만들고,
-- bench/insert_hourly.py가 silver_day_xs에서 1시간 구간씩 1번 INSERT한다 (insert_xs.sql).
-- 매시 들어온 데이터를 컴팩션하기 전의 모양이다. OPTIMIZE·VACUUM을 하지 않는다 (작은 파일이 실험 대상).
-- 실행: Athena 콘솔, workgroup gh-archive. 문을 하나씩 선택해서 순서대로 실행한다 (README.md).
-- <LAKE_BUCKET>은 terraform -chdir=infra/terraform/main output -raw lake_bucket 값으로 바꾼다.

-- 1/4 빈 테이블 만들기. 칸 종류는 silver(models/silver/silver_events.sql)와 같다.
create table gh_archive_bench_silver_hourly_xs.silver_events (
    event_id string,
    event_type string,
    created_at timestamp,
    actor_id bigint,
    actor_login string,
    repo_id bigint,
    repo_name string
)
partitioned by (day(created_at))
location 's3://<LAKE_BUCKET>/bench/silver_hourly_xs/silver_events/'
tblproperties (
    'table_type' = 'ICEBERG',
    'format' = 'PARQUET',
    'write_compression' = 'ZSTD'
);

-- (여기서 터미널) python bench/insert_hourly.py --scale xs --allow-cloud
-- 1번 INSERT. 끝나면 아래를 실행한다.

-- 2/4 날짜 파티션별 데이터 파일 수·크기. README.md의 표에 적는다.
-- Athena의 $files에는 partition 칸이 없어서, 파일 경로의 created_at_day=YYYY-MM-DD로 날짜를 꺼낸다.
select
    regexp_extract(file_path, 'created_at_day=([0-9-]+)', 1) as day,
    count(*) as data_files,
    sum(record_count) as records,
    sum(file_size_in_bytes) as bytes,
    min(file_size_in_bytes) as min_file_bytes,
    max(file_size_in_bytes) as max_file_bytes
from gh_archive_bench_silver_hourly_xs."silver_events$files"
group by regexp_extract(file_path, 'created_at_day=([0-9-]+)', 1);

-- 3/4 행 수가 silver_day_xs와 같은지. 두 값이 같아야 한다.
select
    (select count(*) from gh_archive_bench_silver_hourly_xs.silver_events) as hourly_events,
    (select count(*) from gh_archive_bench_silver_day_xs.silver_events) as silver_day_events;

-- 4/4 스냅샷 수와 마지막 스냅샷 ID. 스냅샷은 INSERT마다 하나씩 생긴다 (기대: 1개).
-- README.md의 표에는 마지막 스냅샷 ID를 적는다.
select
    count(*) as snapshots,
    max_by(snapshot_id, committed_at) as last_snapshot_id
from gh_archive_bench_silver_hourly_xs."silver_events$snapshots";
