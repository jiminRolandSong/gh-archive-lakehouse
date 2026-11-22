-- silver_pr_labels: labeled 이벤트의 payload.labels(PR의 현재 라벨 전체)를 펼쳐 라벨 1개 = 1행 (ADR-016)
with labeled as (
    select
        id as event_id,
        created_at,
        (repo ->> 'id')::bigint as repo_id,
        repo ->> 'name' as repo_name,
        (actor ->> 'id')::bigint as actor_id,
        (payload -> 'pull_request' ->> 'number')::int as pr_number,
        payload -> 'labels' as labels
    from read_json(
        {source},
        format = 'newline_delimited',
        maximum_object_size = 50000000,
        columns = {
            id: 'VARCHAR', type: 'VARCHAR', created_at: 'TIMESTAMP',
            actor: 'JSON', repo: 'JSON', payload: 'JSON'
        }
    )
    where type = 'PullRequestEvent'
      and (payload ->> 'action') = 'labeled'
)

select
    event_id,
    created_at,
    repo_id,
    repo_name,
    actor_id,
    pr_number,
    label ->> 'name' as label_name,
    label ->> 'color' as label_color
from labeled, unnest(from_json(labels, '["JSON"]')) as t (label)
