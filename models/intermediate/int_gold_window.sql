-- gold 계산 기간의 시작 시각 (한 행). ADR-023.
-- 가장 최근 데이터 날짜를 포함해 gold_window_days일(기본 90). 실행 날짜가 아니라 데이터 기준이라,
-- 데이터가 7월뿐이면 7월로 계산하고, 11월 데이터가 들어오면 7월이 자연히 빠진다.
-- 레이크에는 7월(벤치마크 고정 기간)과 2026-11-28부터만 있다. 기간을 자르지 않으면
-- "행 7개" 이동합과 lag(7)이 7월 31일과 11월 28일을 이어 붙인다.
select
    date_add(
        'day',
        -({{ var('gold_window_days') }} - 1),
        date_trunc('day', max(created_at))
    ) as window_start
from {{ ref('silver_events') }}
