with events as (

    select
        actor_id,
        actor_login,
        repo_id,
        repo_name,
        event_type,
        {{ get_event_category('event_type') }} as event_category,
        date_day,
        created_at
    from {{ ref('int_gold_events') }}

),

aggregated as (

    select
        actor_id,
        date_day,

        -- actor_login도 username 변경 시 같은 날 여러 값 가능 → 대표값 채택
        max_by(actor_login, created_at) as actor_login,

        count(*) as total_events,
        count_if(event_category = 'code') as code_contributions,
        count_if(event_category = 'issue') as issue_interactions,
        count_if(event_category = 'star') as stars_given,
        count(distinct repo_id) as unique_repos_touched,
        {{ safe_divide("count_if(event_category = 'code')", 'count(*)') }}
            as code_contribution_ratio

    from events
    group by actor_id, date_day

)

select * from aggregated
