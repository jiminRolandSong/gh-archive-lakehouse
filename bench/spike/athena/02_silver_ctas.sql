-- 스파이크 #6 1/4: 7월 22일 0~11시로 silver 스파이크 테이블 생성 (Iceberg, day 파티션)
-- <SPIKE_BUCKET> 을 스파이크 버킷 이름으로 바꾼다 (terraform output spike_bucket).
CREATE TABLE gh_archive_spike.silver_spike
WITH (
    table_type = 'ICEBERG',
    is_external = false,
    location = 's3://<SPIKE_BUCKET>/warehouse/silver_spike/',
    partitioning = ARRAY['day(created_at)'],
    format = 'PARQUET',
    write_compression = 'ZSTD'
) AS
SELECT
    id AS event_id,
    type AS event_type,
    CAST(from_iso8601_timestamp(created_at) AS timestamp(6)) AS created_at,
    actor.id AS actor_id,
    actor.login AS actor_login,
    repo.id AS repo_id,
    repo.name AS repo_name
FROM gh_archive_spike.raw_events
WHERE year = 2026 AND month = 7 AND day = 22 AND hour < 12;
