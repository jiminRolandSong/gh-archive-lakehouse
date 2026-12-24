with events as (

    select
        repo_name,
        -- 이벤트 종류를 활동 분류로 묶는다 (macros/get_event_category.sql). 프로그래밍 언어 데이터는 없다.
        {{ get_event_category('event_type') }} as event_category,
        event_type,
        date_day,
        actor_id
    from {{ ref('int_gold_events') }}

),

daily as (

    select
        date_day,
        event_category,
        count(*) as event_count,
        count(distinct actor_id) as unique_contributors,
        count(distinct repo_name) as unique_repos

    from events
    group by 1, 2

),

with_growth as (

    select
        date_day,
        event_category,
        event_count,
        unique_contributors,
        unique_repos,

        -- week-over-week growth rate per category
        lag(event_count, 7) over (
            partition by event_category
            order by date_day
        ) as event_count_7d_ago,

        {{ safe_divide(
            'event_count - lag(event_count, 7) over (partition by event_category order by date_day)',
            'lag(event_count, 7) over (partition by event_category order by date_day)'
        ) }} as wow_growth_rate

    from daily

)

select * from with_growth
