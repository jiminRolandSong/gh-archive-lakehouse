with labels as (
    select * from {{ ref('int_pr_labels') }}
),

daily_counts as (

    select
        date_day,
        label_name,
        -- 라벨이 붙은 PR 수 (ADR-016). PR 하나 = (repo_id, pr_number).
        -- Athena는 여러 칸 count(distinct a, b)가 없어서 두 값을 이은 문자열로 센다.
        -- 둘 중 하나가 null이면 이은 값도 null이라 세지 않는다 (Snowflake 기준값과 같음).
        count(
            distinct cast(repo_id as varchar) || '/' || cast(pr_number as varchar)
        ) as labeled_pr_count,
        count(distinct repo_id) as unique_repos
    from labels
    group by 1, 2
),

ranked as (

    select
        date_day,
        label_name,
        labeled_pr_count,
        unique_repos,
        rank() over (
            partition by date_day
            order by labeled_pr_count desc
        ) as daily_rank

    from daily_counts

)

select
    date_day,
    label_name,
    labeled_pr_count,
    unique_repos,
    daily_rank
from ranked
where daily_rank <= 20
