-- silver_hourly_xs에 1시간 구간 하나를 넣는다 (ADR-031). bench/insert_hourly.py가 1번 실행한다.
-- 파라미터 ? 두 개 = 구간 시작·끝 시각을 2026-07-22 14:00:00부터 센 시간 수 (정수, 예: 0과 1).
-- 원본은 고정 테이블 silver_day_xs라 다 넣으면 행이 silver_day_xs와 같다.
insert into gh_archive_bench_silver_hourly_xs.silver_events
select
    event_id,
    event_type,
    created_at,
    actor_id,
    actor_login,
    repo_id,
    repo_name
from gh_archive_bench_silver_day_xs.silver_events
where
    created_at >= date_add('hour', ?, timestamp '2026-07-22 14:00:00')
    and created_at < date_add('hour', ?, timestamp '2026-07-22 14:00:00')
