-- silver_pr_labels: PR 라벨 1개 = 1행 (ADR-006, ADR-016).
-- labeled 이벤트의 payload.labels(그 시점 PR의 라벨 전체)를 펼친다.
-- payload.pull_request에는 id, url, number, head, base만 있다 (2025-10 GitHub Events API 변경).
-- day(created_at) 파티션: 날짜 범위 교체가 삭제 파일 없이 처리되게 한다 (ADR-022).
{{ config(
    materialized='incremental',
    incremental_strategy='append',
    on_schema_change='fail',
    full_refresh=false,
    partitioned_by=['day(created_at)'],
    pre_hook="{{ delete_run_days() }}"
) }}

with labeled as (
    select
        event_id,
        created_at,
        actor,
        repo,
        payload
    from {{ ref('bronze_events') }}
    where
        {{ created_at_in_run_days() }}
        and event_type = 'PullRequestEvent'
        and json_extract_scalar(payload, '$.action') = 'labeled'
),

deduplicated as (
    select
        event_id,
        created_at,
        actor,
        repo,
        payload,
        row_number() over (partition by event_id order by created_at) as row_num
    from labeled
)

select
    deduplicated.event_id,
    deduplicated.created_at,
    cast(json_extract_scalar(deduplicated.repo, '$.id') as bigint) as repo_id,
    json_extract_scalar(deduplicated.repo, '$.name') as repo_name,
    cast(json_extract_scalar(deduplicated.actor, '$.id') as bigint) as actor_id,
    cast(
        json_extract_scalar(deduplicated.payload, '$.pull_request.number') as integer
    ) as pr_number,
    json_extract_scalar(labels.label, '$.name') as label_name,
    json_extract_scalar(labels.label, '$.color') as label_color
from deduplicated
cross join
    unnest(
        cast(json_extract(deduplicated.payload, '$.labels') as array(json))
    ) as labels (label)
where deduplicated.row_num = 1
