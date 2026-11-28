-- Q2 contributor_retention (Snowflake 기준값용, ADR-014)
-- v1 mart_contributor_retention 로직: 개발자별 일 집계 -> 첫 활동 월 코호트 -> 월별 잔존.
-- 마트가 쓰는 칸(code_contributions)만 집계한다.
-- (v1 int_developer_activity의 나머지 칸은 마트에서 안 쓴다.)
-- retention_rate(나눗셈)는 뺐다. 실수 계산은 엔진마다 자릿수가 달라 결과 해시가 어긋난다.
-- retained_contributors / cohort_size로 다시 구할 수 있다.
-- M(7일)은 한 달 안이라 결과가 한 행이지만, 실행 계획(작업량)은 같다.
-- 읽는 테이블: silver_events (세션 스키마 GH_ARCHIVE.BENCH)
with activity as (
    select
        actor_id,
        cast(created_at as date) as date_day,
        count_if(event_type in (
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
        date_day,
        code_contributions,
        -- 코호트 = 개발자가 처음 보인 달
        -- date_trunc 결과 타입이 엔진마다 달라서(date / timestamp) date로 맞춘다.
        cast(date_trunc(
            'month', min(date_day) over (partition by actor_id)
        ) as date) as cohort_month
    from activity
),

retention as (
    select
        cohort_month,
        cast(date_trunc('month', date_day) as date) as activity_month,
        datediff(
            'month', cohort_month, cast(date_trunc('month', date_day) as date)
        ) as months_since_first,
        count(distinct actor_id) as retained_contributors,
        sum(code_contributions) as total_code_contributions
    from cohorts
    group by cohort_month, cast(date_trunc('month', date_day) as date)
)

select
    cohort_month,
    activity_month,
    months_since_first,
    retained_contributors,
    total_code_contributions,
    -- 코호트 크기 = 코호트 첫 달의 잔존 인원
    first_value(retained_contributors) over (
        partition by cohort_month
        order by months_since_first
    ) as cohort_size
from retention
