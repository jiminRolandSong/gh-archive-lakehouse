-- Snowflake 기준값 준비 1/3: 7월 M(2026-07-20 ~ 07-26, UTC) raw 적재 (사람이 1회 실행)
-- 근거: docs/spike/phase1-results.md #4 결정, ADR-015 §4, ADR-016
-- - v1 스테이지(GH_ARCHIVE.RAW.GH_ARCHIVE_STAGE = raw 버킷의 raw/)에서 별도 테이블에 적재한다.
--   기존 GH_ARCHIVE.RAW.RAW_EVENTS(6월)에는 섞지 않는다.
-- - 측정 전용 웨어하우스 BENCH_WH(X-Small)를 만든다. 크레딧이 v1 웨어하우스와 섞이지 않고,
--   콜드 측정 때 마음대로 멈췄다 켤 수 있다.
-- 비용: X-Small 1크레딧/시간, 60초 최소 과금. 적재(gz 약 3.5GB, 파일 168개)는 몇 분 걸린다.
-- Snowsight 워크시트에서 GH_ARCHIVE에 권한이 있는 역할로 위에서부터 한 문장씩 실행한다.

-- 1) 측정 전용 웨어하우스: 60초 쉬면 멈춤, 한 문장 최대 1시간 (실수로 오래 도는 것 방지)
create warehouse if not exists bench_wh
warehouse_size = 'XSMALL'
auto_suspend = 60
auto_resume = true
initially_suspended = true
statement_timeout_in_seconds = 3600;

use warehouse bench_wh;

create schema if not exists gh_archive.bench;

use schema gh_archive.bench;

-- 2) 파일 확인 (적재 전). 기대값: 파일 168개, 합계 약 3.5GB (스파이크 실측 3,497.8MB)
--    0개면 스테이지 URL이 raw/를 가리키지 않거나 스테이지 권한 문제다. 거기서 멈추고 알린다.
list @gh_archive.raw.gh_archive_stage/year=2026/month=07/
pattern = '.*day=2[0-6]/hour=[0-9]{2}/[^/]*[.]json[.]gz';

select
    count(*) as file_count,
    sum("size") as total_bytes  -- noqa: RF04
from table(result_scan(last_query_id()));

-- 3) raw 테이블: v1 RAW.RAW_EVENTS와 같은 칸
create table if not exists raw_events_july (
    id string,
    type string,  -- noqa: RF04
    actor variant,
    repo variant,
    payload variant,
    created_at timestamp_ntz
);

-- 4) 적재: v1 Lambda의 COPY와 같은 변환과 파일 형식.
--    다른 점은 ON_ERROR. 한 행이라도 실패하면 전체를 멈춘다 (다른 엔진과 같은 데이터여야 하므로).
--    테이블별 적재 기록이 있어서 다시 실행해도 같은 파일을 두 번 넣지 않는다.
copy into raw_events_july (id, type, actor, repo, payload, created_at)
from (
    select
        $1:id::string,
        $1:type::string,
        $1:actor::variant,
        $1:repo::variant,
        $1:payload::variant,
        $1:created_at::timestamp_ntz
    from @gh_archive.raw.gh_archive_stage/year=2026/month=07/
)
pattern = '.*day=2[0-6]/hour=[0-9]{2}/[^/]*[.]json[.]gz'
file_format = (
    type = 'JSON'
    compression = 'gzip'
    strip_outer_array = false
    ignore_utf8_errors = true
)
on_error = 'ABORT_STATEMENT';

-- 5) 적재 기록: 기대값 파일 168개, 오류 0
select
    count(*) as files_loaded,
    sum(row_count) as rows_loaded,
    sum(error_count) as errors
from table(gh_archive.information_schema.copy_history(
    table_name => 'GH_ARCHIVE.BENCH.RAW_EVENTS_JULY',
    start_time => dateadd('hour', -6, current_timestamp())
));
