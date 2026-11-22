-- silver_events: 벤치마크 쿼리가 쓰는 7칸 (설계 §4, ADR-006)
select
    id as event_id,
    type as event_type,
    created_at,
    (actor ->> 'id')::bigint as actor_id,
    actor ->> 'login' as actor_login,
    (repo ->> 'id')::bigint as repo_id,
    repo ->> 'name' as repo_name
from read_json(
    {source},
    format = 'newline_delimited',
    maximum_object_size = 50000000,
    columns = {
        id: 'VARCHAR', type: 'VARCHAR', created_at: 'TIMESTAMP',
        actor: 'JSON', repo: 'JSON'
    }
)
