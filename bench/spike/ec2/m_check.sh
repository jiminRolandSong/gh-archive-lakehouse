#!/bin/bash
# 스파이크: silver "너무 작음" 기준 ② (설계 §5, ADR-015 §5).
# M 규모(2026-07-20~26) raw → bronze·silver Parquet(크기표) → PostgreSQL 적재 → 임시 Q1~Q3를 DuckDB·PG로 실행.
# setup.sh 다음에 실행한다 (venv, duckdb, PostgreSQL 준비). 사용법: RAW_BUCKET=<raw 버킷> bash m_check.sh
set -euo pipefail

RAW_BUCKET="${RAW_BUCKET:?RAW_BUCKET 환경 변수를 설정하세요}"
WORK="$HOME/spike"
REPO="$WORK/gh-archive-lakehouse"
cd "$WORK"

# 1) M 규모 raw 7일 (같은 리전이라 전송 요금 없음). raw_m/day=DD/hour=HH/파일
for day in 20 21 22 23 24 25 26; do
  aws s3 cp --recursive --quiet "s3://$RAW_BUCKET/raw/year=2026/month=07/day=$day/" "raw_m/day=$day/"
done
echo "raw 파일 수: $(find raw_m -name '*.json.gz' | wc -l) (168개여야 함), 크기: $(du -sh raw_m | cut -f1)"

# 2) bronze·silver Parquet과 M 크기표
./venv/bin/python "$REPO/bench/spike/measure_day.py" "raw_m/day=*/hour=*/*.json.gz" \
  --out "$WORK/m_0720" --memory-limit 10GB | tee "$WORK/measure_m.json"

# 3) PostgreSQL 적재 (기존 silver_events를 지우고 M으로 다시 만든다)
SILVER_DIR="$WORK/m_0720" bash "$REPO/bench/spike/ec2/pg_load.sh"

# 4) 임시 Q1~Q3, DuckDB·PG 각각 콜드 3회·웜 3회
./venv/bin/python "$REPO/bench/spike/ec2/m_queries.py" --parquet "$WORK/m_0720/silver_events.parquet" \
  | tee "$WORK/m_queries.json"
