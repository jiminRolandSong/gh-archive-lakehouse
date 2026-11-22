#!/bin/bash
# EC2 스파이크 준비 (ADR-017): 저장소, Python 환경, 7월 22일(S) raw → silver Parquet
# 사용법: RAW_BUCKET=<raw 버킷> bash setup.sh
set -euo pipefail

RAW_BUCKET="${RAW_BUCKET:?RAW_BUCKET 환경 변수를 설정하세요}"
WORK="$HOME/spike"
mkdir -p "$WORK/raw"
cd "$WORK"

# 1) 저장소 (공개 저장소라 인증 없이 받는다)
if [ ! -d gh-archive-lakehouse ]; then
  git clone --depth 1 https://github.com/jiminRolandSong/gh-archive-lakehouse.git
fi

# 2) Python 가상환경과 DuckDB (노트북 스파이크와 같은 버전)
PY="$(command -v python3.12 || command -v python3.11 || command -v python3)"
if [ ! -d venv ]; then
  "$PY" -m venv venv
fi
./venv/bin/pip install -q duckdb==1.5.5
echo "python: $("$PY" --version), duckdb: $(./venv/bin/python -c 'import duckdb; print(duckdb.__version__)')"

# 3) 7월 22일 raw (같은 리전이라 전송 요금 없음). raw/hour=HH/파일 구조로 받는다.
aws s3 cp --recursive --quiet "s3://$RAW_BUCKET/raw/year=2026/month=07/day=22/" raw/
echo "raw 파일 수: $(find raw -name '*.json.gz' | wc -l) (24개여야 함)"

# 4) bronze·silver Parquet과 크기표 (bench/spike/measure_day.py)
./venv/bin/python gh-archive-lakehouse/bench/spike/measure_day.py "raw/hour=*/*.json.gz" \
  --out "$WORK/s_0722" --memory-limit 8GB | tee "$WORK/measure_s_0722.json"
