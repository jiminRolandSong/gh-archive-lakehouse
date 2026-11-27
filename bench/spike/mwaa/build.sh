#!/usr/bin/env bash
# MWAA Serverless용 코드 zip을 만든다 (스파이크 #1).
# 결과: dist/mwaa_code.zip  (zip 루트에 run_dbt.py, gh_spike/, dbt_lib/)
# 필요: bash, pip(파이썬 버전 무관, --platform으로 3.12 휠을 받음), git, zip
set -euo pipefail
cd "$(dirname "$0")"

DBT_CORE_VERSION="${DBT_CORE_VERSION:-1.12.0}"
DBT_ATHENA_VERSION="${DBT_ATHENA_VERSION:-1.11.2}"
DBT_UTILS_VERSION="1.3.0"

rm -rf build dist && mkdir -p build/stage/dbt_lib dist

pip install --quiet --target build/stage/dbt_lib \
  --platform manylinux2014_x86_64 --platform manylinux_2_28_x86_64 \
  --python-version 3.12 --implementation cp --only-binary=:all: \
  "dbt-core==${DBT_CORE_VERSION}" "dbt-athena==${DBT_ATHENA_VERSION}"

# 크기 줄이기 (250MB 한도):
#  - bin/dbt-core-experimental-parser (145MB): --v2-parser 플래그를 쓸 때만 실행되는 실험용 바이너리
#  - *-stubs: 타입 힌트 전용 (mypy_boto3_* 는 dbt-athena가 실행 중 import하므로 남긴다)
#  - boto3/botocore/s3transfer/pyyaml: 사전 설치본이 우선이라 넣어도 쓰이지 않는다
cd build/stage/dbt_lib
rm -rf bin dbt_core_experimental_parser* ./*-stubs* \
       boto3 boto3-* botocore botocore-* s3transfer s3transfer-* yaml _yaml PyYAML-* pyyaml-*
find . -name __pycache__ -type d -prune -exec rm -rf {} +
cd ../../..

cp src/run_dbt.py src/.airflowignore build/stage/
cp -r src/gh_spike build/stage/gh_spike
mkdir -p build/stage/gh_spike/dbt_packages
git clone --quiet --depth 1 --branch "${DBT_UTILS_VERSION}" \
  https://github.com/dbt-labs/dbt-utils.git build/stage/gh_spike/dbt_packages/dbt_utils
rm -rf build/stage/gh_spike/dbt_packages/dbt_utils/{.git,integration_tests,docs,.github}

(cd build/stage && zip -qr ../../dist/mwaa_code.zip . -x "*__pycache__*" "*.pyc")

echo "uncompressed: $(du -sm build/stage | cut -f1) MB (limit 250)"
echo "zip:          $(du -sm dist/mwaa_code.zip | cut -f1) MB"
