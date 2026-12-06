#!/bin/bash
# DuckDB "로컬 사본 vs S3 직접 읽기" 1회 비교 (ADR-011, 6단계). 저장소 루트에서: bash bench/ec2/s3_compare.sh
# 회차(run_round.sh)가 잰 로컬 사본 결과와 같은 테이블(silver_day S·M)·같은 쿼리를 S3에서 바로 읽어 잰다.
# 같은 리전이라 전송 요금은 0, S3 GET 요청 요금만 든다 (아주 작음). 재현성 회차가 아니라 1회만 잰다.
# 결과 파일: bench/results/duckdb_s3_silver_day_<규모>_<시각>.jsonl (data_location_id = s3)
set -euo pipefail
cd "$(dirname "$0")/../.."
# shellcheck disable=SC1091
source bench/ec2/env.sh

for scale in s m; do
  python bench/engines/duckdb_engine.py --layout silver_day --scale "$scale" \
    --data-location s3 --allow-cloud --official
done
# S3에서 읽은 답이 로컬·다른 엔진과 같은지 (run 이름: duckdb/silver_day/s3)
python bench/check_consistency.py bench/results --write bench/results
