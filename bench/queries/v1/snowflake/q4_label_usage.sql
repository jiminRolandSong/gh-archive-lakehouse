-- Q4 label_usage (Snowflake 기준값용, ADR-014, ADR-016)
-- 라벨별 "라벨이 붙은 PR 수" 일별 Top 20.
-- PR 하나 = (repo_id, pr_number). 같은 PR에 labeled 이벤트가 여러 번 와도 한 번만 센다.
-- 의미: 그날 라벨 이벤트 시점에 그 라벨이 붙어 있던 PR 수. 떼어진 라벨은 반영하지 않는다.
-- 정렬은 하네스가 한다 (ORDER BY 없음).
-- 읽는 테이블: silver_pr_labels (세션 스키마 GH_ARCHIVE.BENCH)
--   payload.labels를 펼친 테이블, 라벨 1개 = 1행
with daily_counts as (
    select
        cast(created_at as date) as date_day,
        label_name,
        count(distinct repo_id, pr_number) as labeled_pr_count,
        count(distinct repo_id) as unique_repos
    from silver_pr_labels
    group by cast(created_at as date), label_name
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
