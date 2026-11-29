-- Q3 language_trends (PostgreSQL, ADR-014, ADR-021). 로직은 Snowflake 기준값 SQL과 같다
-- 이벤트 분류별 일 집계 -> 전날 값과 비교.
-- v1 mart_language_trends는 7일 전과 비교한다. M(7일)에서는 7일 전 값이 모두 null이라
-- 벤치마크에서는 전날 비교로 바꿨다 (ADR-021). 작업 모양(분류별 일 집계 -> lag 창 함수)은 같다.
-- gold 마트는 7일 전 비교 그대로 둔다.
-- 이름과 달리 실제 언어 데이터는 없고, 이벤트 분류(get_event_category 매크로)로 집계한다.
-- 증가율(나눗셈)은 뺐다. event_count와 event_count_prev_day로 다시 구할 수 있다.
-- "전날"은 그 분류의 바로 앞 행이다 (v1의 lag(7)과 같은 방식). 그 분류가 없는 날이 있으면
-- 달력 전날과 다를 수 있다.
-- 읽는 테이블: silver_events (실행기가 search_path로 규모·레이아웃별 스키마를 고른다, ADR-029)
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
    lag(event_count, 1) over (
        partition by event_category
        order by date_day
    ) as event_count_prev_day
from daily
