-- 스파이크 임시 Q2 (4단계 동결 전): v1 mart_contributor_retention 로직.
-- M(7일)은 한 달 안이라 코호트가 하나지만, 실행 계획(작업량)은 같다. 마지막에 요약값 한 행만 낸다.
with activity as (
    select
        actor_id,
        date_trunc('day', created_at) as date_day,
        count(*) filter (where event_type in (
                'PushEvent', 'PullRequestEvent', 'PullRequestReviewEvent',
                'PullRequestReviewCommentEvent', 'CommitCommentEvent')) as code_contributions
    from silver_events
    group by 1, 2
),

cohorts as (
    select
        actor_id,
        date_day,
        code_contributions,
        date_trunc('month', min(date_day) over (partition by actor_id)) as cohort_month
    from activity
),

retention as (
    select
        cohort_month,
        date_trunc('month', date_day) as activity_month,
        count(distinct actor_id) as retained_contributors,
        sum(code_contributions) as total_code_contributions
    from cohorts
    group by 1, 2
),

with_cohort_size as (
    select
        *,
        first_value(retained_contributors) over (
            partition by cohort_month order by activity_month
        ) as cohort_size
    from retention
)

select
    count(*) as result_rows,
    cast(sum(retained_contributors) as bigint) as sum_retained,
    cast(sum(cohort_size) as bigint) as sum_cohort_size,
    cast(sum(total_code_contributions) as bigint) as sum_code
from with_cohort_size
