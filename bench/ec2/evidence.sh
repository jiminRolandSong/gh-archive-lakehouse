#!/bin/bash
# 5단계 근거 기록 (ADR-031 결정 3). 저장소 루트에서: bash bench/ec2/evidence.sh
# 시간 측정이 아니라서 측정 회차와 따로, 회차가 모두 끝난 뒤 한 번 돈다.
# - 파일·행 그룹·칸별 크기 (inspect_files.py): 레이아웃 4개 × M (S는 노트북에서 기록함)
# - DuckDB 쿼리 프로파일 (duckdb_profile.py): 레이아웃 4개 × M (S는 노트북에서 기록함)
set -euo pipefail
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh

for layout in silver_day silver_nopart silver_hourly bronze_day; do
  python bench/inspect_files.py --layout "$layout" --scale m --write
  python bench/engines/duckdb_profile.py --layout "$layout" --scale m --write
done
