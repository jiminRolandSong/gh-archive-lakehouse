-- PostgreSQL 벤치마크 테이블 (bench/pg_load.py가 실행, ADR-008·015·029)
-- 칸과 타입은 고정 테이블(Iceberg silver)과 같다. 스키마는 적재 스크립트가 search_path로 정한다
-- (<레이아웃>_<규모>_<heap|index>, 예: silver_day_m_heap).
create table silver_events (
    event_id text,
    event_type text,
    created_at timestamp,
    actor_id bigint,
    actor_login text,
    repo_id bigint,
    repo_name text
);

create table silver_pr_labels (
    event_id text,
    created_at timestamp,
    repo_id bigint,
    repo_name text,
    actor_id bigint,
    pr_number integer,
    label_name text,
    label_color text
);

-- 어떤 Iceberg 스냅샷에서 적재했는지 (CLAUDE.md §5-3). 실행기가 결과 행에 옮겨 적는다.
create table load_info (
    table_name text,
    iceberg_snapshot_id bigint,
    loaded_at timestamptz
);
