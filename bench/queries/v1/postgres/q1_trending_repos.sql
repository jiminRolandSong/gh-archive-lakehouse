-- Q1 trending_repos (PostgreSQL, ADR-014, ADR-021). 로직은 Snowflake 기준값 SQL과 같다
-- v1 mart_trending_repos 로직: 저장소별 일 집계 -> 7일 이동합 -> 날짜별 Top 100.
-- 순위 기준은 7일 이동 "고유 기여자 합"이다 (ADR-021, 기존: 별 수).
-- PostgreSQL에는 count_if가 없어 count(*) filter (where ...)로 쓴다.
-- 엔진 간 결과 비교(행 수 + 정렬 후 해시)를 위해:
--   - repo_name은 뺐다. max_by는 같은 시각 동점이면 엔진마다 값이 달라질 수 있다.
--   - 날짜는 date 타입, 출력은 정수 칸만. 정렬은 하네스가 한다 (ORDER BY 없음).
-- 읽는 테이블: silver_events (실행기가 search_path로 규모·레이아웃별 스키마를 고른다, ADR-029)
with daily as (
    select
        repo_id,
        cast(created_at as date) as date_day,
        count(*) filter (where event_type = 'WatchEvent') as star_count,
        count(*) filter (where event_type = 'ForkEvent') as fork_count,
        count(*) filter (where event_type in (
            'PushEvent',
            'PullRequestEvent',
            'PullRequestReviewEvent',
            'PullRequestReviewCommentEvent',
            'CommitCommentEvent'
        )) as code_event_count,
        count(distinct actor_id) as unique_contributors
    from silver_events
    group by repo_id, cast(created_at as date)
),

rolling as (
    -- 창 정의를 칸마다 쓴다 (Snowflake 기준값 SQL과 모양을 같게 둔다).
    -- v1과 같이 "행 7개"다. 활동이 없는 날은 행이 없으므로 달력 7일과 다를 수 있다.
    select
        repo_id,
        date_day,
        star_count,
        unique_contributors,
        sum(star_count) over (
            partition by repo_id order by date_day
            rows between 6 preceding and current row
        ) as rolling_7d_stars,
        sum(fork_count) over (
            partition by repo_id order by date_day
            rows between 6 preceding and current row
        ) as rolling_7d_forks,
        sum(code_event_count) over (
            partition by repo_id order by date_day
            rows between 6 preceding and current row
        ) as rolling_7d_code_events,
        sum(unique_contributors) over (
            partition by repo_id order by date_day
            rows between 6 preceding and current row
        ) as rolling_7d_contributors
    from daily
),

ranked as (
    select
        repo_id,
        date_day,
        star_count,
        unique_contributors,
        rolling_7d_stars,
        rolling_7d_forks,
        rolling_7d_code_events,
        rolling_7d_contributors,
        rank() over (
            partition by date_day
            order by rolling_7d_contributors desc
        ) as trending_rank
    from rolling
)

select
    repo_id,
    date_day,
    star_count,
    unique_contributors,
    rolling_7d_stars,
    rolling_7d_forks,
    rolling_7d_code_events,
    rolling_7d_contributors,
    trending_rank
from ranked
where trending_rank <= 100
