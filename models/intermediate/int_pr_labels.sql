-- gold 계산 기간 안의 PR 라벨 (라벨 1개 = 1행).
-- 펼치기는 silver_pr_labels가 이미 했다 (payload.labels, ADR-016).
select
    labels.event_id,
    labels.repo_id,
    labels.repo_name,
    labels.actor_id,
    labels.created_at,
    cast(labels.created_at as date) as date_day,
    labels.pr_number,
    labels.label_name,
    labels.label_color
from {{ ref('silver_pr_labels') }} as labels
cross join {{ ref('int_gold_window') }} as gold_window
where labels.created_at >= gold_window.window_start
