#!/bin/bash
# PostgreSQL 기본값 측정과 실행 계획 기록 (ADR-030 결정 3). 저장소 루트에서: bash bench/ec2/pg_default.sh
# 1) 기본값으로 되돌려 힙·인덱스 × Q1~Q3 × M 측정 (pg_settings_id = default).
#    엔진 비교 표에는 넣지 않고 "설정이 실행 계획을 바꾼 사례"로 따로 보고한다.
# 2) 쿼리 × 스키마마다 EXPLAIN (ANALYZE, BUFFERS, SETTINGS)를 기본값·ADR-028 설정 양쪽으로
#    bench/results/explain_pg_<쿼리>_<스키마>_<설정>_<시각>.txt에 남긴다.
# 3) ADR-028 설정으로 되돌린다 (마지막에 설정 값을 출력한다).
# 4단계의 pg_default_q1.sh(힙 Q1만)를 ADR-030에 따라 넓혔다.
set -euo pipefail
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh
QUERIES="q1_trending_repos q2_contributor_retention q3_language_trends"
SCHEMAS="silver_day_m_heap silver_day_m_index"

explain() {
  local query="$1" schema="$2" settings_id="$3"
  local out
  out="bench/results/explain_pg_${query%%_*}_${schema}_${settings_id}_$(date -u +%Y%m%dT%H%M%SZ).txt"
  {
    echo "set search_path to ${schema};"
    echo "explain (analyze, buffers, settings)"
    cat "bench/queries/v1/postgres/${query}.sql"
    echo ";"
  } | psql -X -v ON_ERROR_STOP=1 > "$out"
  echo "EXPLAIN: $out"
}

python bench/ec2/pg_settings.py reset
for pg_layout in heap index; do
  # shellcheck disable=SC2086
  python bench/engines/postgres_engine.py --layout silver_day --scale m --pg-layout "$pg_layout" \
    --queries $QUERIES --settings-id default --official
done
for query in $QUERIES; do
  for schema in $SCHEMAS; do
    explain "$query" "$schema" default
  done
done

python bench/ec2/pg_settings.py apply
for query in $QUERIES; do
  for schema in $SCHEMAS; do
    explain "$query" "$schema" tuned
  done
done
