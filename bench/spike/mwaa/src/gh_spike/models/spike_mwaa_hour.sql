-- 7월 22일 14시 한 시간분(약 16만 행, 스캔 약 21MB)을 Iceberg 테이블로 만든다.
-- dbt_utils 매크로를 하나 써서 번들한 패키지가 실제로 로드되는지도 함께 확인한다.
select
    {{ dbt_utils.generate_surrogate_key(['id']) }} as event_sk,
    id as event_id,
    type as event_type,
    cast(from_iso8601_timestamp(created_at) as timestamp(6)) as created_at,
    actor.login as actor_login,
    repo.name as repo_name
from {{ source('raw', 'raw_events') }}
where year = 2026 and month = 7 and day = 22 and hour = 14
