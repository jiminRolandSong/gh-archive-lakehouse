#!/bin/bash
# 측정 한 회차 (2차: 5단계 레이아웃 실험 + 6단계 엔진 비교, ADR-030·031·033).
# 저장소 루트에서: bash bench/ec2/run_round.sh r1   (세 회차를 이어서 돌리는 것은 run_session.sh)
# 엔진을 동시에 실행하지 않는다 (CLAUDE.md §5-6). 순서: DuckDB → Athena → PostgreSQL 힙 → 인덱스.
# - DuckDB: 레이아웃 6개 × S·M + silver_day L. 레이아웃마다 재는 쿼리는 common.LAYOUTS
# - Athena: silver_day·silver_nopart × S·M + silver_day L (bronze는 Athena로 읽지 않는다, CLAUDE.md §6)
# - PostgreSQL 힙·인덱스, ADR-028 설정: M은 전 쿼리, L은 Q1·Q5·Q6만 (ADR-033 결정 8)
# 이 회차가 만든 결과 파일 목록을 data/rounds/<회차>.txt에 남긴다 (check_repro.py 입력).
# 환경 기록(인스턴스, CPU, 1분 간격 sar)은 bench/results/env_<회차>_<시각>.txt (ADR-033 결정 6).
set -euo pipefail
ROUND="${1:?회차 이름을 주세요 (r1, r2, r3)}"
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh

mkdir -p data/rounds
marker="data/rounds/.$ROUND.start"
touch "$marker"

# 환경 기록. sar는 1분에 한 번 커널 카운터만 읽어서 측정 시간에 주는 영향이 거의 없다.
env_file="bench/results/env_${ROUND}_$(date -u +%Y%m%dT%H%M%SZ).txt"
sar_file="data/rounds/$ROUND.sar"
snapshot() {
  echo "== $1 $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  uptime
  free -m
  df -m /
}
{
  token=$(curl -s -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token)
  echo "instance_id: $(curl -s -H "X-aws-ec2-metadata-token: $token" http://169.254.169.254/latest/meta-data/instance-id)"
  lscpu
  snapshot start
} > "$env_file"
rm -f "$sar_file"
sar -o "$sar_file" 60 > /dev/null 2>&1 &
sar_pid=$!
finish_env() {
  kill "$sar_pid" 2>/dev/null || true
  {
    snapshot end
    LC_ALL=C sar -u -f "$sar_file" || true
    LC_ALL=C sar -d -p -f "$sar_file" || true
  } >> "$env_file"
}
trap finish_env EXIT

duckdb() { python bench/engines/duckdb_engine.py --layout "$1" --scale "$2" --official; }
athena() { python bench/engines/athena_engine.py --layout "$1" --scale "$2" --allow-cloud --official; }

for scale in s m; do
  for layout in silver_day silver_nopart silver_hourly silver_day_rg24 silver_day_sorted bronze_day; do
    duckdb "$layout" "$scale"
  done
done
duckdb silver_day l

for scale in s m; do
  for layout in silver_day silver_nopart; do
    athena "$layout" "$scale"
  done
done
athena silver_day l

for pg_layout in heap index; do
  python bench/engines/postgres_engine.py --layout silver_day --scale m --pg-layout "$pg_layout" --official
done
if [ -f data/pg_l_ready ]; then
  for pg_layout in heap index; do
    python bench/engines/postgres_engine.py --layout silver_day --scale l --pg-layout "$pg_layout" \
      --queries q1_trending_repos q5_one_day q6_one_repo --official
  done
else
  echo "PG L 건너뜀 (setup.sh에서 적재를 중단함)"
fi

find bench/results -name '*.jsonl' -newer "$marker" \
  ! -name 'consistency_*' ! -name 'repro_*' ! -name 'postgres_load_*' \
  ! -name 'files_*' ! -name 'explain_*' | sort > "data/rounds/$ROUND.txt"
echo "회차 $ROUND 결과 파일:"
cat "data/rounds/$ROUND.txt"

# 엔진·레이아웃 간 정합성 (Snowflake 기준값 M Q1~Q4, E5 bronze Q4 포함). 불일치면 여기서 멈춘다.
python bench/check_consistency.py bench/results --write bench/results
