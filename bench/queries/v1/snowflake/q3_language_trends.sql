-- Q3 language_trends (Snowflake 기준값용, ADR-014)
-- v1 mart_language_trends 로직: 이벤트 분류별 일 집계 -> 7일 전 값과 비교.
-- 이름과 달리 실제 언어 데이터는 없고, 이벤트 분류(get_event_category 매크로)로 집계한다.
-- wow_growth_rate(나눗셈)는 뺐다. 실수 계산은 엔진마다 자릿수가 달라 결과 해시가 어긋난다.
-- event_count와 event_count_7d_ago로 다시 구할 수 있다.
-- M(7일)에서는 7일 전 값이 모두 null이지만, 실행 계획(작업량)은 같다.
-- 읽는 테이블: silver_events (세션 스키마 GH_ARCHIVE.BENCH)
with categorized as (
    select
        actor_id,
        repo_name,
        cast(created_at as date) as date_day,
        -- v1 macros/get_event_category.sql과 같은 분류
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
        end as event_category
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
    group by date_day, event_category
)

select
    date_day,
    event_category,
    event_count,
    unique_contributors,
    unique_repos,
    lag(event_count, 7) over (
        partition by event_category
        order by date_day
    ) as event_count_7d_ago
from daily
