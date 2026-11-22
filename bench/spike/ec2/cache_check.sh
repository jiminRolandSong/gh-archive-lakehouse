#!/bin/bash
# 스파이크 #11: 콜드 상태를 실제로 만들 수 있는지 확인 (ADR-010). 결과는 bench/CACHES.md의 근거가 된다.
#   - OS 페이지 캐시: drop_caches
#   - DuckDB: 새 프로세스 + OS 캐시 비우기
#   - PostgreSQL: 서비스 재시작(공유 버퍼 비우기) + OS 캐시 비우기, EXPLAIN (ANALYZE, BUFFERS)로 hit/read 확인
# pg_load.sh 다음에 실행한다. 사용법: bash cache_check.sh
set -euo pipefail

WORK="$HOME/spike"
cd "$WORK"
PARQUET="$WORK/s_0722/silver_events.parquet"

drop_os_cache() {
  sync
  echo 3 | sudo tee /proc/sys/vm/drop_caches > /dev/null
}

duckdb_query() {
  # 매번 새 프로세스로 실행한다 (DuckDB 자체 캐시 없음).
  ./venv/bin/python - <<PY
import duckdb, time
started = time.time()
duckdb.sql("select count(distinct repo_id), count(*) from '$PARQUET'").fetchall()
print(f"{time.time() - started:.3f}")
PY
}

echo "=== DuckDB: 콜드 (OS 캐시 비운 뒤 새 프로세스) 3회"
for i in 1 2 3; do drop_os_cache; echo "cold $i: $(duckdb_query)초"; done
echo "=== DuckDB: 웜 (캐시 유지, 새 프로세스) 3회"
for i in 1 2 3; do echo "warm $i: $(duckdb_query)초"; done

# 인덱스를 끄고 테이블 전체를 읽게 한다 (힙 레이아웃). 인덱스만 읽는 쿼리는 B-tree 37MB만 읽어 차이가 작다.
PG_QUERY="set enable_indexonlyscan=off; set enable_indexscan=off; set enable_bitmapscan=off; explain (analyze, buffers, summary on) select count(distinct repo_id), count(*) from silver_events;"

echo "=== PostgreSQL: 콜드 (재시작 + OS 캐시 비우기) 3회. 'shared read'가 크고 'hit'이 작아야 콜드"
for i in 1 2 3; do
  sudo systemctl restart postgresql
  drop_os_cache
  echo "--- cold $i"
  sudo -u postgres psql -qAt -c "$PG_QUERY" | grep -E "Buffers|Execution Time" | sed -n '1p;$p'
done
echo "=== PostgreSQL: 웜 (재시작 없이) 3회. 'hit'이 늘어야 웜"
for i in 1 2 3; do
  echo "--- warm $i"
  sudo -u postgres psql -qAt -c "$PG_QUERY" | grep -E "Buffers|Execution Time" | sed -n '1p;$p'
done
echo "shared_buffers: $(sudo -u postgres psql -qAt -c 'show shared_buffers')"
