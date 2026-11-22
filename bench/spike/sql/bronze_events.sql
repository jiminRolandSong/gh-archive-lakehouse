-- bronze: 공통 칸 + payload를 JSON 문자열 그대로 (설계 §4)
select
    id as event_id,
    type as event_type,
    created_at,
    actor::varchar as actor,
    repo::varchar as repo,
    payload::varchar as payload
from read_json(
    {source},
    format = 'newline_delimited',
    maximum_object_size = 50000000,
    columns = {
        id: 'VARCHAR', type: 'VARCHAR', created_at: 'TIMESTAMP',
        actor: 'JSON', repo: 'JSON', payload: 'JSON'
    }
)
