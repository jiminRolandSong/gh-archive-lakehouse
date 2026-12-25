-- silver_day_rg24에 넣을 하루치 행 (bench/write_pyiceberg_tables.py, ADR-033 결정 4).
-- 파라미터 ? = silver_day 로컬 사본의 하루 파일. 행 순서는 원본 파일 그대로 둔다 (행 그룹 나누기만 바꾸려고).
select
    event_id,
    event_type,
    created_at,
    actor_id,
    actor_login,
    repo_id,
    repo_name
from read_parquet(?)
