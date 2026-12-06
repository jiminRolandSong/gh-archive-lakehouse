-- Q4 label_usage, bronze 판 (DuckDB, 실험 E5, ADR-031 결정 2). 질문은 v1 Q4와 같다 (ADR-016):
-- 라벨별 "라벨이 붙은 PR 수" 일별 Top 20. PR 하나 = (repo_id, pr_number).
-- v1 Q4는 미리 펼쳐 둔 silver_pr_labels(타입 칸)를 읽고, 이 쿼리는 bronze_events의 JSON 문자열을
-- 그 자리에서 파싱한다. 같은 규모에서 v1 Q4와 결과 해시가 같아야 E5 측정이 유효하다.
-- 펼치는 규칙은 silver_pr_labels 모델(models/silver/silver_pr_labels.sql)과 같다:
--   PullRequestEvent 중 action = 'labeled'인 이벤트의 payload.labels(그 시점 PR의 라벨 전체)를 펼친다.
-- 중복 제거(같은 event_id)는 하지 않는다. 같은 event_id의 행은 내용(created_at, repo, payload)이 같아서
-- 아래 집계가 모두 count(distinct ...)인 이 질문의 답을 바꾸지 않는다. 결과 해시 비교가 이를 확인한다.
-- 정렬은 하네스가 한다 (ORDER BY 없음).
-- 읽는 테이블: bronze_events (실행기가 레이아웃 bronze_day의 로컬 사본을 가리키는 뷰로 만든다, ADR-029·031)
with labeled as (
    select
        created_at,
        repo,
        payload
    from bronze_events
    where
        event_type = 'PullRequestEvent'
        and json_extract_string(payload, '$.action') = 'labeled'
),

pr_labels as (
    -- 라벨 1개 = 1행. labels가 없거나 빈 배열이면 행이 생기지 않는다 (Athena cross join unnest와 같다).
    select
        created_at,
        cast(json_extract_string(repo, '$.id') as bigint) as repo_id,
        cast(json_extract_string(payload, '$.pull_request.number') as integer) as pr_number,
        unnest(cast(json_extract(payload, '$.labels') as json [])) as label
    from labeled
),

daily_counts as (
    select
        cast(created_at as date) as date_day,
        json_extract_string(label, '$.name') as label_name,
        -- v1 Q4(DuckDB)와 같은 방법: (repo_id, pr_number) 묶음, 둘 중 하나라도 null이면 세지 않는다.
        count(distinct case
            when repo_id is not null and pr_number is not null
                then (repo_id, pr_number)
        end) as labeled_pr_count,
        count(distinct repo_id) as unique_repos
    from pr_labels
    group by cast(created_at as date), json_extract_string(label, '$.name')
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
