#!/bin/bash
# PostgreSQL 기본값 vs ADR-028 설정 비교 기록 (ADR-028 결정 1). 저장소 루트에서: bash bench/ec2/pg_default_q1.sh
# 1) 기본값으로 되돌려 힙 × Q1 × M 측정 (pg_settings_id = default, 엔진 비교 표에는 넣지 않는다)
# 2) 기본값·ADR-028 설정 각각 Q1의 EXPLAIN (ANALYZE, BUFFERS)를 bench/results/explain_*.txt로 남긴다
#    (스파이크의 "콜드가 웜보다 약 179초 김" 원인 확인: 임시 파일 읽기·쓰기를 본다)
# 3) ADR-028 설정으로 되돌린다
set -euo pipefail
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh

explain_q1() {
  local schema="$1" settings_id="$2"
  local out
  out="bench/results/explain_pg_q1_${schema}_${settings_id}_$(date -u +%Y%m%dT%H%M%SZ).txt"
  {
    echo "set search_path to ${schema};"
    echo "explain (analyze, buffers, settings)"
    cat bench/queries/v1/postgres/q1_trending_repos.sql
    echo ";"
  } | psql -X -v ON_ERROR_STOP=1 > "$out"
  echo "EXPLAIN: $out"
}

python bench/ec2/pg_settings.py reset
python bench/engines/postgres_engine.py --layout silver_day --scale m --pg-layout heap \
  --queries q1_trending_repos --settings-id default --official
explain_q1 silver_day_m_heap default

python bench/ec2/pg_settings.py apply
explain_q1 silver_day_m_heap tuned
explain_q1 silver_day_m_index tuned
