-- 스파이크 #6·#7 준비: S3 raw JSON을 읽는 Athena 외부 테이블 (파티션 프로젝션, MSCK 불필요)
-- <RAW_BUCKET> 을 raw 버킷 이름으로 바꿔서 실행한다. workgroup: gh-archive-spike
CREATE EXTERNAL TABLE IF NOT EXISTS gh_archive_spike.raw_events (
    id string,
    type string,
    actor struct<id: bigint, login: string>,
    repo struct<id: bigint, name: string>,
    payload string,
    created_at string
)
PARTITIONED BY (year int, month int, day int, hour int)
ROW FORMAT SERDE 'org.openx.data.jsonserde.JsonSerDe'
LOCATION 's3://<RAW_BUCKET>/raw/'
TBLPROPERTIES (
    'projection.enabled' = 'true',
    'projection.year.type' = 'integer',
    'projection.year.range' = '2026,2026',
    'projection.month.type' = 'integer',
    'projection.month.range' = '1,12',
    'projection.month.digits' = '2',
    'projection.day.type' = 'integer',
    'projection.day.range' = '1,31',
    'projection.day.digits' = '2',
    'projection.hour.type' = 'integer',
    'projection.hour.range' = '0,23',
    'projection.hour.digits' = '2',
    'storage.location.template' = 's3://<RAW_BUCKET>/raw/year=${year}/month=${month}/day=${day}/hour=${hour}/'
);

-- 확인: 7월 22일 14시 행 수 (약 16만 건 예상, 스캔 약 21MB)
SELECT count(*) AS row_count
FROM gh_archive_spike.raw_events
WHERE year = 2026 AND month = 7 AND day = 22 AND hour = 14;
