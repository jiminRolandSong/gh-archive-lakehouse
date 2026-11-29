-- Q5 특정 하루 조회 (PostgreSQL, ADR-014, ADR-029). 실험 E1(파티션 건너뛰기)용.
-- 2026-07-22 하루의 이벤트를 종류별로 집계한다. 07-22는 XS~L 모든 규모에 들어 있다.
-- day(created_at) 파티션이면 다른 날짜 파일을 열지 않아도 된다. S 테이블은 07-22 하루뿐이라
-- 건너뛸 파일이 없다 (차이 없음이 기준선). 차이는 M에서 본다.
-- 결과는 정수·문자열 칸만, ORDER BY 없음 (ADR-021).
-- 읽는 테이블: silver_events (실행기가 search_path로 규모·레이아웃별 스키마를 고른다, ADR-029)
select
    event_type,
    count(*) as event_count,
    count(distinct actor_id) as unique_actors,
    count(distinct repo_id) as unique_repos
from silver_events
where
    created_at >= timestamp '2026-07-22 00:00:00'
    and created_at < timestamp '2026-07-23 00:00:00'
group by event_type
