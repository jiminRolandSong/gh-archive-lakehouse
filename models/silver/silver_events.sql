-- silver_events: 벤치마크 쿼리가 쓰는 7칸 (ADR-006). day(created_at) 파티션, 정렬 없음 (ADR-007).
-- event_id 중복 제거: GH Archive는 같은 이벤트를 이웃한 두 시간 파일에 넣기도 한다
-- (7월 M에서 12건). event_id마다 첫 행 하나만 남긴다. Snowflake 기준값과 같은 규칙이다.
-- 증분: 처리 날짜 범위를 지우고 다시 넣는다 (macros/run_days.sql, ADR-022).
{{ config(
    materialized='incremental',
    incremental_strategy='append',
    on_schema_change='fail',
    full_refresh=false,
    partitioned_by=['day(created_at)'],
    pre_hook="{{ delete_run_days() }}"
) }}

with bronze as (
    select
        event_id,
        event_type,
        created_at,
        actor,
        repo
    from {{ ref('bronze_events') }}
    where {{ created_at_in_run_days() }}
),

deduplicated as (
    select
        event_id,
        event_type,
        created_at,
        actor,
        repo,
        row_number() over (partition by event_id order by created_at) as row_num
    from bronze
)

select
    event_id,
    event_type,
    created_at,
    cast(json_extract_scalar(actor, '$.id') as bigint) as actor_id,
    json_extract_scalar(actor, '$.login') as actor_login,
    -- repo가 빈 객체 {}인 이벤트가 있다 (7월 M ForkEvent 4건) → repo_id·repo_name null
    cast(json_extract_scalar(repo, '$.id') as bigint) as repo_id,
    json_extract_scalar(repo, '$.name') as repo_name
from deduplicated
where row_num = 1
