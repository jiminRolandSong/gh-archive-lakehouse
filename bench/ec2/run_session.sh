#!/bin/bash
# 2차 측정 전체를 이어서 돌린다: 1~3회차 → 재현성 판정(2·3회차) → 근거 기록 (ADR-033 결정 2).
# 저장소 루트에서: LAKE_BUCKET=<버킷 이름> bash bench/ec2/run_session.sh
# 단계마다 결과를 S3 bench-results/에 올린다. 중간에 멈추거나 자동 중지돼도 그때까지의 결과는 남는다.
# 회차의 정합성 검사가 실패하면 거기서 멈춘다 (CLAUDE.md §5-7). 재현성 실패는 멈추지 않고 판정 파일로 남긴다.
set -euo pipefail
: "${LAKE_BUCKET:?LAKE_BUCKET에 lake 버킷 이름을 주세요 (bench/ec2/README.md 3번)}"
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh
export PYTHONUNBUFFERED=1

session="bench/results/ec2_session_$(date -u +%Y%m%d)"
mkdir -p "$session"
cp ~/setup.log "$session/" 2>/dev/null || true

upload() {
  cp data/rounds/r?.txt "$session/" 2>/dev/null || true
  aws s3 cp bench/results/ "s3://$LAKE_BUCKET/bench-results/" --recursive --only-show-errors \
    --exclude "snowflake_native_*"
}
trap upload EXIT

for round in r1 r2 r3; do
  echo "$(date -u +%H:%M:%SZ) $round 시작"
  bash bench/ec2/run_round.sh "$round" > "$session/$round.log" 2>&1
  upload
done

# 1회차는 예열이라 판정에 쓰지 않는다. 실패한 칸이 있으면 종료 코드가 1이지만 정해 둔 절차라 계속한다.
echo "$(date -u +%H:%M:%SZ) 재현성 판정"
python bench/check_repro.py data/rounds/r2.txt data/rounds/r3.txt --write bench/results > "$session/repro.log" 2>&1 \
  || echo "재현성 실패 칸 있음 (또는 오류): $session/repro.log 확인"
tail -1 "$session/repro.log"

echo "$(date -u +%H:%M:%SZ) 근거 기록"
bash bench/ec2/evidence.sh > "$session/evidence.log" 2>&1
echo "$(date -u +%H:%M:%SZ) 끝"
