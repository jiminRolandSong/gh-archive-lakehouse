-- Q6 특정 저장소 하나 조회 (PostgreSQL, ADR-014, ADR-029). 실험 E3(정렬과 파일별 min/max 통계)용.
-- 저장소 = XS 구간(2026-07-22 14시)에 이벤트가 가장 많은 repo_id (같으면 작은 repo_id).
-- 모든 규모에서 결과가 나온다. 고른 근거: repo_id 1196782692 (XS 172건, 활동자 1명, PushEvent만.
-- 2026-11-29 XS 고정 테이블에서 확인. 저장소 이름은 결과·비교에 쓰지 않는다)
-- 정렬 없는 테이블에서는 거의 모든 파일의 repo_id 범위에 이 값이 들어 있어 건너뛸 파일이 없다.
-- 결과는 날짜·정수·문자열 칸만, ORDER BY 없음 (ADR-021).
-- 읽는 테이블: silver_events (실행기가 search_path로 규모·레이아웃별 스키마를 고른다, ADR-029)
select
    cast(created_at as date) as date_day,
    event_type,
    count(*) as event_count,
    count(distinct actor_id) as unique_actors
from silver_events
where repo_id = 1196782692
group by cast(created_at as date), event_type
