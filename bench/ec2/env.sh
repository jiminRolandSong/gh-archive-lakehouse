# 측정용 EC2 셸 환경 (source bench/ec2/env.sh). 저장소 루트에서 쓴다.
# PostgreSQL: 로컬 소켓 + peer 인증 (OS 사용자 이름 = PG 역할, setup.sh가 만든다)
export PGHOST=/run/postgresql
export PGDATABASE=gh_archive_bench
# shellcheck disable=SC1091
source .venv/bin/activate
