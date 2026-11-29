#!/bin/bash
# 측정 한 회차 (4단계 PR 9, ADR-028 결정 2). 저장소 루트에서: bash bench/ec2/run_round.sh r1
# M 규모 정식 측정: DuckDB → Athena → PostgreSQL 힙 → 인덱스 (엔진을 동시에 실행하지 않는다, CLAUDE.md §5-6).
# PG는 1차 범위인 Q1~Q3만 (ADR-015). 이 회차가 만든 결과 파일 목록을 data/rounds/<회차>.txt에 남긴다.
set -euo pipefail
ROUND="${1:?회차 이름을 주세요 (r1, r2)}"
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh

mkdir -p data/rounds
marker="data/rounds/.$ROUND.start"
touch "$marker"
PG_QUERIES="q1_trending_repos q2_contributor_retention q3_language_trends"

python bench/engines/duckdb_engine.py --layout silver_day --scale m --official
python bench/engines/athena_engine.py --layout silver_day --scale m --allow-cloud --official
# shellcheck disable=SC2086
python bench/engines/postgres_engine.py --layout silver_day --scale m --pg-layout heap --queries $PG_QUERIES --official
# shellcheck disable=SC2086
python bench/engines/postgres_engine.py --layout silver_day --scale m --pg-layout index --queries $PG_QUERIES --official

find bench/results -name '*.jsonl' -newer "$marker" \
  ! -name 'consistency_*' ! -name 'repro_*' ! -name 'postgres_load_*' | sort > "data/rounds/$ROUND.txt"
echo "회차 $ROUND 결과 파일:"
cat "data/rounds/$ROUND.txt"

# 엔진 간 정합성 (Snowflake 기준값 M Q1~Q4 포함). 불일치면 여기서 멈춘다.
python bench/check_consistency.py bench/results --write bench/results
