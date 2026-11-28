#!/bin/bash
# 스파이크 #10: silver S(7월 22일)를 PostgreSQL 16에 적재하는 시간, 인덱스 생성 시간과 크기
# setup.sh 다음에 실행한다. 사용법: bash pg_load.sh
# M 규모처럼 다른 Parquet을 적재할 때: SILVER_DIR=~/spike/m_0720 bash pg_load.sh (m_check.sh가 부른다)
set -euo pipefail

WORK="$HOME/spike"
cd "$WORK"
SILVER_DIR="${SILVER_DIR:-$WORK/s_0722}"
CSV=/tmp/silver_events.csv   # postgres 사용자가 읽을 수 있는 위치

# Parquet → CSV (PG COPY 입력). DuckDB가 변환한다.
./venv/bin/python - <<PY
import duckdb, time
started = time.time()
duckdb.sql("copy (select * from '$SILVER_DIR/silver_events.parquet') to '$CSV' (header)")
print(f"parquet → csv: {time.time() - started:.1f}초")
PY
chmod 644 "$CSV"
ls -l "$CSV"

sudo -u postgres psql -v ON_ERROR_STOP=1 <<SQL
\timing on
select version();
drop table if exists silver_events;
create table silver_events (
    event_id text,
    event_type text,
    created_at timestamp,
    actor_id bigint,
    actor_login text,
    repo_id bigint,
    repo_name text
);
\echo '--- 적재 (COPY)'
\copy silver_events from '$CSV' with (format csv, header)
\echo '--- 통계 갱신'
vacuum analyze silver_events;
\echo '--- 인덱스: created_at BRIN, repo_id B-tree (ADR-015)'
create index silver_brin_created_at on silver_events using brin (created_at);
create index silver_btree_repo_id on silver_events (repo_id);
\timing off
select count(*) as rows from silver_events;
select
    pg_size_pretty(pg_table_size('silver_events')) as heap,
    pg_size_pretty(pg_relation_size('silver_brin_created_at')) as brin,
    pg_size_pretty(pg_relation_size('silver_btree_repo_id')) as btree;
SQL

# CSV는 메모리 기반 /tmp에 있으므로 적재 뒤 지운다 (M은 수 GB)
rm -f "$CSV"
