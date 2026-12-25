#!/bin/bash
# 근거 기록 (ADR-031 결정 3, ADR-033). 저장소 루트에서: bash bench/ec2/evidence.sh
# 시간 측정이 아니라서 측정 회차와 따로, 회차가 모두 끝난 뒤 한 번 돈다.
# - 파일·행 그룹·칸별 크기 (inspect_files.py)와 DuckDB 쿼리 프로파일 (duckdb_profile.py):
#   레이아웃 6개 × M, 2차에 새로 만든 테이블은 S도, silver_day L (나머지 S는 노트북에서 기록함)
# - PG 실행 계획 EXPLAIN (ANALYZE, BUFFERS, SETTINGS): 디스크에서 읽은 양의 근거 (ADR-033 결정 5)
#   M × 전 쿼리, L × Q1·Q5·Q6. 30분을 넘으면 실행하지 않은 계획만 남긴다.
# - PG 칸 통계 (pg_stats의 correlation 등, BRIN 근거) → bench/results/pg_stats_<스키마>_<시각>.txt
set -euo pipefail
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh

record_files() {
  python bench/inspect_files.py --layout "$1" --scale "$2" --write
  python bench/engines/duckdb_profile.py --layout "$1" --scale "$2" --write
}

for layout in silver_day silver_nopart silver_hourly silver_day_rg24 silver_day_sorted bronze_day; do
  record_files "$layout" m
done
record_files silver_day_rg24 s
record_files silver_day_sorted s
record_files silver_day l

explain() {
  local schema="$1" query="$2" options="$3" out="$4"
  {
    echo "set search_path to ${schema};"
    echo "set statement_timeout = '30min';"
    echo "explain (${options})"
    cat "bench/queries/v1/postgres/${query}.sql"
    echo ";"
  } | psql -X -v ON_ERROR_STOP=1 > "$out"
}

record_pg() {
  local schema="$1" query out
  shift
  for query in "$@"; do
    out="bench/results/explain_pg_${query%%_*}_${schema}_tuned_$(date -u +%Y%m%dT%H%M%SZ).txt"
    if ! explain "$schema" "$query" "analyze, buffers, settings" "$out"; then
      explain "$schema" "$query" "settings" "$out"
      echo "(30분 안에 끝나지 않았거나 오류가 나서 실행하지 않은 계획만 남김)" >> "$out"
    fi
    echo "EXPLAIN: $out"
  done
  out="bench/results/pg_stats_${schema}_$(date -u +%Y%m%dT%H%M%SZ).txt"
  {
    echo "set search_path to ${schema};"
    cat bench/inspect/pg_column_stats.sql
  } | psql -X -v ON_ERROR_STOP=1 > "$out"
  echo "PG 칸 통계: $out"
}

for pg_layout in heap index; do
  record_pg "silver_day_m_$pg_layout" q1_trending_repos q2_contributor_retention q3_language_trends \
    q4_label_usage q5_one_day q6_one_repo q7a_all_columns q7b_two_columns
  if [ -f data/pg_l_ready ]; then
    record_pg "silver_day_l_$pg_layout" q1_trending_repos q5_one_day q6_one_repo
  fi
done
