#!/bin/bash
# 측정 한 회차: 5단계 레이아웃 실험 + 6단계 엔진 비교 1차 (ADR-028 결정 2, ADR-030 결정 1, ADR-031).
# 저장소 루트에서: bash bench/ec2/run_round.sh r1
# 엔진을 동시에 실행하지 않는다 (CLAUDE.md §5-6). 순서: DuckDB → Athena → PostgreSQL 힙 → 인덱스.
# - DuckDB: 레이아웃 4개 × S·M. 레이아웃마다 재는 쿼리는 common.LAYOUTS (silver_day 전체, nopart Q5, hourly Q1~Q3, bronze Q4)
# - Athena: silver_day·silver_nopart × S·M (E1·E4·엔진 비교. bronze는 Athena로 읽지 않는다, CLAUDE.md §6)
# - PostgreSQL: silver_day M × Q1~Q3 × 힙·인덱스, ADR-028 설정 (1차 범위, ADR-015)
# 이 회차가 만든 결과 파일 목록을 data/rounds/<회차>.txt에 남긴다 (check_repro.py 입력).
set -euo pipefail
ROUND="${1:?회차 이름을 주세요 (r1, r2)}"
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh

mkdir -p data/rounds
marker="data/rounds/.$ROUND.start"
touch "$marker"
PG_QUERIES="q1_trending_repos q2_contributor_retention q3_language_trends"

for scale in s m; do
  for layout in silver_day silver_nopart silver_hourly bronze_day; do
    python bench/engines/duckdb_engine.py --layout "$layout" --scale "$scale" --official
  done
done
for scale in s m; do
  for layout in silver_day silver_nopart; do
    python bench/engines/athena_engine.py --layout "$layout" --scale "$scale" --allow-cloud --official
  done
done
# shellcheck disable=SC2086
python bench/engines/postgres_engine.py --layout silver_day --scale m --pg-layout heap --queries $PG_QUERIES --official
# shellcheck disable=SC2086
python bench/engines/postgres_engine.py --layout silver_day --scale m --pg-layout index --queries $PG_QUERIES --official

find bench/results -name '*.jsonl' -newer "$marker" \
  ! -name 'consistency_*' ! -name 'repro_*' ! -name 'postgres_load_*' \
  ! -name 'files_*' ! -name 'explain_*' | sort > "data/rounds/$ROUND.txt"
echo "회차 $ROUND 결과 파일:"
cat "data/rounds/$ROUND.txt"

# 엔진·레이아웃 간 정합성 (Snowflake 기준값 M Q1~Q4, E5 bronze Q4 포함). 불일치면 여기서 멈춘다.
python bench/check_consistency.py bench/results --write bench/results
