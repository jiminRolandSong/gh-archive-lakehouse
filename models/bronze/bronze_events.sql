-- bronze_events: 원본 보존 (ADR-004). 공통 칸 + actor·repo·payload는 JSON 문자열 그대로.
-- E5(JSON 파싱 vs 타입 칸)의 "JSON" 쪽이다. 중복 제거는 silver에서 한다.
-- 증분: 처리 날짜 범위를 지우고 다시 넣는다 (macros/run_days.sql, ADR-022).
-- full_refresh=false: --full-refresh를 줘도 테이블을 다시 만들지 않는다
-- (다시 만들면 이번 범위만 남고 나머지 날짜가 사라진다).
{{ config(
    materialized='incremental',
    incremental_strategy='append',
    on_schema_change='fail',
    full_refresh=false,
    partitioned_by=['day(created_at)'],
    pre_hook="{{ delete_run_days() }}"
) }}

with source as (
    select
        id,
        type,
        created_at,
        actor,
        repo,
        payload
    from {{ source('raw', 'raw_events') }}
    where {{ raw_partitions_for_run_days() }}
),

parsed as (
    select
        id as event_id,
        type as event_type,
        -- 원본은 '2026-07-22T14:00:01Z' 형식 문자열(UTC)
        cast(from_iso8601_timestamp(created_at) as timestamp(6)) as created_at,
        actor,
        repo,
        payload
    from source
)

select
    event_id,
    event_type,
    created_at,
    actor,
    repo,
    payload
from parsed
where {{ created_at_in_run_days() }}
