-- gold 계산 기간 안의 silver_events (ADR-023). 마트는 silver를 직접 읽지 않고 이 모델을 거친다.
-- v1 stg_gh_events 자리다 (파싱·중복 제거는 silver가 이미 했다).
select
    events.event_id,
    events.event_type,
    events.created_at,
    cast(events.created_at as date) as date_day,
    events.actor_id,
    events.actor_login,
    events.repo_id,
    events.repo_name
from {{ ref('silver_events') }} as events
cross join {{ ref('int_gold_window') }} as gold_window
where events.created_at >= gold_window.window_start
