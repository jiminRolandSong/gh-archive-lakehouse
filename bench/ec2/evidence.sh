#!/bin/bash
# 5단계 근거 기록 (ADR-031 결정 3). 저장소 루트에서: bash bench/ec2/evidence.sh
# 시간 측정이 아니라서 측정 회차와 따로, 회차가 모두 끝난 뒤 한 번 돈다.
# - 파일·행 그룹·칸별 크기 (inspect_files.py): 레이아웃 4개 × M (S는 노트북에서 기록함)
# - DuckDB 쿼리 프로파일 (duckdb_profile.py): 레이아웃 4개 × M (S는 노트북에서 기록함)
# - PG 칸 통계 (pg_stats의 correlation 등, BRIN 근거): 힙·인덱스 스키마 × M → bench/results/pg_stats_<스키마>_<시각>.txt
#   2026-12-06 세션에서는 채팅으로 붙인 명령의 따옴표 오류로 빈 파일만 남았다. SQL을 파일로 빼서 다시 생기지 않게 한다.
set -euo pipefail
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh

for layout in silver_day silver_nopart silver_hourly bronze_day; do
  python bench/inspect_files.py --layout "$layout" --scale m --write
  python bench/engines/duckdb_profile.py --layout "$layout" --scale m --write
done

for schema in silver_day_m_heap silver_day_m_index; do
  out="bench/results/pg_stats_${schema}_$(date -u +%Y%m%dT%H%M%SZ).txt"
  {
    echo "set search_path to ${schema};"
    cat bench/inspect/pg_column_stats.sql
  } | psql -X -v ON_ERROR_STOP=1 > "$out"
  echo "PG 칸 통계: $out"
done
