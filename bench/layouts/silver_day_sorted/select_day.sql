-- silver_day_sorted에 넣을 하루치 행 (bench/write_pyiceberg_tables.py, 실험 E3, ADR-013).
-- 파라미터 ? = silver_day 로컬 사본의 하루 파일. 파티션(하루) 안에서 repo_id로 정렬한다.
-- created_at, event_id는 같은 repo_id 안의 순서를 하나로 정해 다시 만들어도 같은 파일이 나오게 하려는 것이다.
select
    event_id,
    event_type,
    created_at,
    actor_id,
    actor_login,
    repo_id,
    repo_name
from read_parquet(?)
order by repo_id, created_at, event_id
