-- Q4 label_usage (Athena, ADR-014, ADR-016). 로직은 Snowflake 기준값 SQL과 같다
-- 라벨별 "라벨이 붙은 PR 수" 일별 Top 20.
-- PR 하나 = (repo_id, pr_number). 같은 PR에 labeled 이벤트가 여러 번 와도 한 번만 센다.
-- 의미: 그날 라벨 이벤트 시점에 그 라벨이 붙어 있던 PR 수. 떼어진 라벨은 반영하지 않는다.
-- 정렬은 하네스가 한다 (ORDER BY 없음).
-- 읽는 테이블: silver_pr_labels (실행기가 규모·레이아웃별 Glue 데이터베이스를 쿼리 컨텍스트로 고른다, ADR-029)
--   payload.labels를 펼친 테이블, 라벨 1개 = 1행
with daily_counts as (
    select
        cast(created_at as date) as date_day,
        label_name,
        -- Snowflake의 count(distinct repo_id, pr_number)와 같다. Athena(Trino)는 칸 여러 개를 받지 않으므로
        -- row(repo_id, pr_number) 묶음으로 센다. Snowflake처럼 둘 중 하나라도 null이면 세지 않는다.
        count(distinct case
            when repo_id is not null and pr_number is not null
                then row(repo_id, pr_number)
        end) as labeled_pr_count,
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
