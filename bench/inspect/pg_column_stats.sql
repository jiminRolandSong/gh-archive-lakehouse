-- PG 칸 통계 (BRIN 근거, 6단계 "BRIN과 Iceberg min/max 통계").
-- correlation: 물리 순서와 그 칸 값 순서의 상관 (1 또는 -1에 가까울수록 BRIN이 범위를 잘 건너뛴다).
-- 실행 전에 search_path를 대상 스키마로 둔다 (evidence.sh). ANALYZE가 끝난 테이블이어야 값이 있다 (pg_load.py가 VACUUM ANALYZE).
select
    schemaname,
    tablename,
    attname,
    correlation,
    n_distinct,
    null_frac
from pg_stats
where
    schemaname = current_schema()
    and tablename = 'silver_events'
    and attname in ('created_at', 'repo_id', 'actor_id')
order by attname;
