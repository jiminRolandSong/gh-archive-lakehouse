-- 스파이크 임시 Q1 (4단계 동결 전): v1 mart_trending_repos 로직. repo_name은 뺐다.
-- 엔진 간 결과 비교를 위해 마지막에 요약값 한 행만 낸다. DuckDB·PostgreSQL 공통 문법.
with daily as (
    select
        repo_id,
        date_trunc('day', created_at) as date_day,
        count(*) filter (where event_type = 'WatchEvent') as star_count,
        count(*) filter (where event_type = 'ForkEvent') as fork_count,
        count(*) filter (where event_type in (
                'PushEvent', 'PullRequestEvent', 'PullRequestReviewEvent',
                'PullRequestReviewCommentEvent', 'CommitCommentEvent')) as code_event_count,
        count(distinct actor_id) as unique_contributors
    from silver_events
    group by 1, 2
),

rolling as (
    select
        *,
        sum(star_count) over w as rolling_7d_stars,
        sum(fork_count) over w as rolling_7d_forks,
        sum(code_event_count) over w as rolling_7d_code_events
    from daily
    window w as (partition by repo_id order by date_day rows between 6 preceding and current row)
),

ranked as (
    select
        *,
        rank() over (partition by date_day order by rolling_7d_stars desc) as trending_rank
    from rolling
)

select
    count(*) as result_rows,
    cast(sum(rolling_7d_stars) as bigint) as sum_stars,
    cast(sum(rolling_7d_code_events) as bigint) as sum_code_events,
    cast(sum(unique_contributors) as bigint) as sum_contributors
from ranked
where trending_rank <= 100
