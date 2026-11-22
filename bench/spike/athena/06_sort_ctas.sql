-- 스파이크 #7: CTAS ORDER BY repo_id가 파일별 repo_id 범위를 좁히는지 (ADR-013)
-- 7월 22일 하루 전체를 raw에서 바로 읽어 정렬 없음 / 정렬 있음 두 테이블을 만든다. 각각 스캔 약 476MB.
-- (처음 버전은 silver_spike에서 복사했으나, 10_partition_delete.sql 이후 비어 있어 raw에서 읽도록 바꿨다.)
DROP TABLE IF EXISTS gh_archive_spike.silver_unsorted;

DROP TABLE IF EXISTS gh_archive_spike.silver_sorted;

CREATE TABLE gh_archive_spike.silver_unsorted
WITH (table_type = 'ICEBERG', is_external = false,
      location = 's3://<SPIKE_BUCKET>/warehouse/silver_unsorted_v2/',
      format = 'PARQUET', write_compression = 'ZSTD')
AS SELECT
    id AS event_id, type AS event_type,
    CAST(from_iso8601_timestamp(created_at) AS timestamp(6)) AS created_at,
    actor.id AS actor_id, actor.login AS actor_login,
    repo.id AS repo_id, repo.name AS repo_name
FROM gh_archive_spike.raw_events
WHERE year = 2026 AND month = 7 AND day = 22;

CREATE TABLE gh_archive_spike.silver_sorted
WITH (table_type = 'ICEBERG', is_external = false,
      location = 's3://<SPIKE_BUCKET>/warehouse/silver_sorted_v2/',
      format = 'PARQUET', write_compression = 'ZSTD')
AS SELECT
    id AS event_id, type AS event_type,
    CAST(from_iso8601_timestamp(created_at) AS timestamp(6)) AS created_at,
    actor.id AS actor_id, actor.login AS actor_login,
    repo.id AS repo_id, repo.name AS repo_name
FROM gh_archive_spike.raw_events
WHERE year = 2026 AND month = 7 AND day = 22
ORDER BY repo_id;
