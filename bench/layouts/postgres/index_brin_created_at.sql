-- PG 인덱스 레이아웃 1/2: created_at BRIN (CLAUDE.md §5-12).
-- 블록 범위별 최솟값·최댓값을 기록해 건너뛴다. Iceberg 파일별 min/max 통계와 같은 원리다.
create index silver_events_brin_created_at on silver_events using brin (created_at)
