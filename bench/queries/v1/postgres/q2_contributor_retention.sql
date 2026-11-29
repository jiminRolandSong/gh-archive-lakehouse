-- Q2 contributor_retention (PostgreSQL, ADR-014, ADR-021). 로직은 Snowflake 기준값 SQL과 같다
-- 개발자별 일 집계 -> 첫 활동 "날" 코호트 -> 0~6일 뒤 잔존.
-- v1 mart_contributor_retention은 월 코호트다. M(7일)은 한 달 안이라 월 코호트가 한 행뿐이어서
-- 벤치마크에서는 날 단위로 바꿨다 (ADR-021). 작업 모양(개발자·날짜 집계 -> 창 함수 min ->
-- 코호트별 count distinct)은 같다. gold 마트는 월 코호트 그대로 둔다.
-- 마트가 쓰는 칸(code_contributions)만 집계한다.
-- PostgreSQL은 datediff가 없다. date끼리 빼면 일수(정수)가 나온다.
-- 잔존율(나눗셈)은 뺐다. retained_contributors / cohort_size로 다시 구할 수 있다.
-- PostgreSQL에는 count_if가 없어 count(*) filter (where ...)로 쓴다.
-- 읽는 테이블: silver_events (실행기가 search_path로 규모·레이아웃별 스키마를 고른다, ADR-029)
with activity as (
    select
        actor_id,
        cast(created_at as date) as activity_day,
        count(*) filter (where event_type in (
            'PushEvent',
            'PullRequestEvent',
            'PullRequestReviewEvent',
            'PullRequestReviewCommentEvent',
            'CommitCommentEvent'
        )) as code_contributions
    from silver_events
    group by actor_id, cast(created_at as date)
),

cohorts as (
    select
        actor_id,
        activity_day,
        code_contributions,
        -- 코호트 = 개발자가 처음 보인 날
        min(activity_day) over (partition by actor_id) as cohort_day
    from activity
),

retention as (
    select
        cohort_day,
        activity_day,
        activity_day - cohort_day as days_since_first,
        count(distinct actor_id) as retained_contributors,
        sum(code_contributions) as total_code_contributions
    from cohorts
    group by cohort_day, activity_day
)

select
    cohort_day,
    activity_day,
    days_since_first,
    retained_contributors,
    total_code_contributions,
    -- 코호트 크기 = 첫날(0일 뒤)의 인원
    first_value(retained_contributors) over (
        partition by cohort_day
        order by days_since_first
    ) as cohort_size
from retention
