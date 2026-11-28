-- 스파이크 임시 Q3 (4단계 동결 전): v1 mart_language_trends 로직 (이벤트 분류별 일 집계 + 7일 전 비교).
-- 마지막에 요약값 한 행만 낸다.
with categorized as (
    select
        date_trunc('day', created_at) as date_day,
        case event_type
            when 'WatchEvent' then 'star'
            when 'ForkEvent' then 'fork'
            when 'PushEvent' then 'code'
            when 'PullRequestEvent' then 'code'
            when 'PullRequestReviewEvent' then 'code'
            when 'PullRequestReviewCommentEvent' then 'code'
            when 'CommitCommentEvent' then 'code'
            when 'IssuesEvent' then 'issue'
            when 'IssueCommentEvent' then 'issue'
            when 'CreateEvent' then 'repo_activity'
            when 'DeleteEvent' then 'repo_activity'
            when 'ReleaseEvent' then 'release'
            when 'MemberEvent' then 'community'
            when 'SponsorshipEvent' then 'community'
            when 'GollumEvent' then 'wiki'
            when 'PublicEvent' then 'repo_activity'
            else 'other'
        end as event_category,
        actor_id,
        repo_name
    from silver_events
),

daily as (
    select
        date_day,
        event_category,
        count(*) as event_count,
        count(distinct actor_id) as unique_contributors,
        count(distinct repo_name) as unique_repos
    from categorized
    group by 1, 2
),

with_growth as (
    select
        *,
        lag(event_count, 7) over (partition by event_category order by date_day) as event_count_7d_ago
    from daily
)

select
    count(*) as result_rows,
    cast(sum(event_count) as bigint) as sum_events,
    cast(sum(unique_contributors) as bigint) as sum_contributors,
    cast(sum(unique_repos) as bigint) as sum_repos,
    count(event_count_7d_ago) as rows_with_7d_ago
from with_growth
