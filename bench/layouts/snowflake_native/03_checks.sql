-- Snowflake 기준값 준비 3/3: 적재와 silver 확인 (사람이 실행, 02 다음)
-- 기대값은 같은 168개 파일을 DuckDB로 읽은 값 (docs/spike/phase1-results.md §2-3b).
-- 하나라도 다르면 측정(③)으로 넘어가지 말고 결과를 공유한다.

use warehouse bench_wh;

use schema gh_archive.bench;

select
    -- 기대값 27,849,201
    (select count(*) from raw_events_july) as raw_rows,
    -- 기대값 27,849,189 (중복 12건)
    (select count(distinct id) from raw_events_july) as raw_unique_ids,
    -- 기대값 27,849,189 (= raw_unique_ids)
    (select count(*) from silver_events) as silver_rows,
    -- 기대값 7
    (
        select count(distinct cast(created_at as date)) from silver_events
    ) as silver_days,
    -- 기대값 2026-07-20 00:00대
    (select min(created_at) from silver_events) as min_created_at,
    -- 기대값 2026-07-26 23:59대
    (select max(created_at) from silver_events) as max_created_at,
    -- 기대값 4: 원본 JSON의 repo가 빈 객체 {}인 ForkEvent 4건 (2026-11-28 확인).
    -- 파싱 실패라면 훨씬 많이 나온다. 4가 아니면 원인을 확인한다
    (
        select count_if(actor_id is null or repo_id is null)
        from silver_events
    ) as null_ids,
    -- 기대값 29,638 (스파이크와 같음. labeled 이벤트에는 중복이 없었다)
    (select count(*) from silver_pr_labels) as label_rows,
    -- 0이어야 한다
    (
        select count_if(pr_number is null or label_name is null)
        from silver_pr_labels
    ) as null_labels;

-- 적재가 끝나면 웨어하우스를 바로 멈춘다 (60초 자동 멈춤을 기다리지 않음)
alter warehouse bench_wh suspend;
