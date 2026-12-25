#!/bin/bash
# 측정용 EC2 준비 (2차, ADR-017·028·029·031·033). 저장소 루트에서: bash bench/ec2/setup.sh
# 1) Python 환경 2) 사본: 레이아웃 6개 × S·M, silver_day L 3) PostgreSQL 역할·DB 4) ADR-028 설정 5) PG 힙·인덱스 적재 M·L(정식 기록)
set -euo pipefail
cd "$(dirname "$0")/../.."
# SSM Session Manager 셸에는 USER가 없다 (2026-12-05 측정에서 확인). PG 역할 이름에 쓴다.
USER="${USER:-$(whoami)}"

echo "인스턴스: $(curl -s -X PUT -H 'X-aws-ec2-metadata-token-ttl-seconds: 60' http://169.254.169.254/latest/api/token \
  | xargs -I{} curl -s -H 'X-aws-ec2-metadata-token: {}' http://169.254.169.254/latest/meta-data/instance-type)"
echo "자동 중지 예약: $(sudo cat /run/systemd/shutdown/scheduled 2>/dev/null | head -1 || echo 확인 못 함)"

# 회차마다 CPU·디스크 기록을 남기는 sar (ADR-033 결정 6)
sudo dnf install -y -q sysstat

# 1) Python (user data가 python3.12를 설치한다)
if [ ! -d .venv ]; then
  python3.12 -m venv .venv
fi
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements-bench.txt

# 2) 사본 (같은 리전이라 전송 요금 없음). 레이아웃 6개 × S·M, L은 엔진 비교용 silver_day만 (ADR-033)
for layout in silver_day silver_nopart silver_hourly silver_day_rg24 silver_day_sorted bronze_day; do
  for scale in s m; do
    .venv/bin/python bench/fetch_tables.py --layout "$layout" --scale "$scale"
  done
done
.venv/bin/python bench/fetch_tables.py --layout silver_day --scale l

# 3) PostgreSQL 역할과 DB. peer 인증이라 OS 사용자 이름과 같은 역할을 만든다.
if ! sudo -u postgres psql -tAc "select 1 from pg_roles where rolname = '$USER'" | grep -q 1; then
  sudo -u postgres createuser --superuser "$USER"
fi
if ! sudo -u postgres psql -tAc "select 1 from pg_database where datname = 'gh_archive_bench'" | grep -q 1; then
  sudo -u postgres createdb --owner "$USER" gh_archive_bench
fi

# shellcheck disable=SC1091
source bench/ec2/env.sh

# 4) 서버 설정 (ADR-028 결정 1)
python bench/ec2/pg_settings.py apply

# 5) 적재: 힙·인덱스 스키마 (적재·인덱스 시간과 크기를 bench/results/에 기록)
python bench/pg_load.py --layout silver_day --scale m --pg-layout heap --official
python bench/pg_load.py --layout silver_day --scale m --pg-layout index --official

# L은 스키마마다 60분을 넘기거나 디스크가 모자라면 그만둔다. 그러면 지우고 PG L 없이 잰다.
# run_round.sh는 data/pg_l_ready가 있을 때만 PG L을 잰다.
rm -f data/pg_l_ready
if timeout 3600 python bench/pg_load.py --layout silver_day --scale l --pg-layout heap --official \
  && timeout 3600 python bench/pg_load.py --layout silver_day --scale l --pg-layout index --official; then
  touch data/pg_l_ready
else
  echo "PG L 적재 중단: 회차에서 PG L을 뺀다"
  psql -X -c 'drop schema if exists silver_day_l_heap cascade' -c 'drop schema if exists silver_day_l_index cascade'
fi
df -h /

echo "준비 끝. 다음은 bench/ec2/README.md 3번 (run_session.sh를 백그라운드로 실행)"
