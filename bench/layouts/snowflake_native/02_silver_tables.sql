-- Snowflake 기준값 준비 2/3: silver 대응 테이블 2개 (사람이 1회 실행, 01 다음)
-- 근거: ADR-006 (silver 스키마), ADR-016 (payload.labels 펼치기), ADR-021
-- Q1~Q4(bench/queries/v1/snowflake/)는 이 두 테이블만 읽는다.
-- - 칸과 이름은 다른 엔진의 silver와 같다. v1 stg_gh_events와 같은 파싱(콜론 경로 + ::형변환).
-- - event_id 중복 제거: M에는 같은 event_id가 두 번 들어온 경우가 12건 있다
--   (phase1-results §2-3b). v1과 같이 event_id마다 첫 행 하나만 남긴다. 3단계 silver도 같은 규칙.
-- - ORDER BY created_at으로 쓴다. 날짜순으로 마이크로 파티션이 나뉘어
--   v1의 cluster_by(날짜), 다른 엔진의 day 파티션과 비슷한 배치가 된다.
--   Q1~Q4는 테이블 전체를 읽으므로 측정값에는 거의 영향이 없다.

use warehouse bench_wh;

use schema gh_archive.bench;

create or replace table silver_events as
select
    id as event_id,
    type as event_type,
    created_at,
    actor:id::number as actor_id,
    actor:login::string as actor_login,
    repo:id::number as repo_id,
    repo:name::string as repo_name
from raw_events_july
qualify row_number() over (partition by id order by created_at) = 1
order by created_at;

-- labeled 이벤트의 payload.labels(그 시점 PR의 라벨 전체)를 펼쳐 라벨 1개 = 1행
create or replace table silver_pr_labels as
with labeled as (
    select
        id as event_id,
        created_at,
        repo:id::number as repo_id,
        repo:name::string as repo_name,
        actor:id::number as actor_id,
        payload:pull_request:number::int as pr_number,
        payload:labels as labels
    from raw_events_july
    where
        type = 'PullRequestEvent'
        and payload:action::string = 'labeled'
    qualify row_number() over (partition by id order by created_at) = 1
)

select
    labeled.event_id,
    labeled.created_at,
    labeled.repo_id,
    labeled.repo_name,
    labeled.actor_id,
    labeled.pr_number,
    f.value:name::string as label_name,
    f.value:color::string as label_color
from labeled,
    lateral flatten(input => labeled.labels) as f
order by labeled.created_at;
