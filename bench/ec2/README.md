# 측정용 EC2: 5단계 레이아웃 실험 + 6단계 엔진 비교 1차 (한 세션)

한국어 · [English](README.en.md)

ADR-017·028·029·030·031. 4단계(2026-12-05)에서 쓴 절차를 넓혔다. 2026-12-06 결정: 5·6단계를 EC2 한 번에 묶는다.
같은 설정으로 **두 회차**를 재서 재현성을 다시 판정한다 (ADR-030 결정 1: 콜드 5회, 다시 실패한 칸은 "불안정").

| 단계 | 무엇 | 예상 시간 |
|---|---|---|
| 준비 `setup.sh` | Python 환경, 레이아웃 4개 × S·M 사본, PG 설정·M 적재 | 25\~30분 |
| 1회차 `run_round.sh r1` | DuckDB 레이아웃 4개 × S·M, Athena silver_day·silver_nopart × S·M, PG 힙·인덱스 × Q1\~Q3 × M | 약 1시간 10분 |
| 2회차 `run_round.sh r2` | 같은 것 | 약 1시간 10분 |
| 재현성 판정 `check_repro.py` | 두 회차 비교 | 1분 |
| PG 기본값 `pg_default.sh` | 기본값 힙·인덱스 × Q1\~Q3 + 쿼리별 EXPLAIN (기본값·ADR-028 설정) | 40\~50분 |
| 근거 `evidence.sh` | M 파일 구조·DuckDB 프로파일 (레이아웃 4개), PG 칸 통계(correlation) | 5분 |
| 로컬 vs S3 `s3_compare.sh` | DuckDB가 silver_day S·M을 S3에서 바로 읽기 1회 (ADR-011) | 10\~15분 |

합계 약 4.5\~5시간. 비용 약 1.5\~2달러 (EC2 m7i.xlarge 약 1달러 + Athena 약 0.3달러 + 디스크).
가장 오래 걸리는 것은 PG 인덱스 Q1 콜드(4단계: 약 214초 × 5회)다.

## 0. 전날까지 (노트북)
- 측정에 쓸 코드가 **main에 머지**돼 있어야 한다. EC2는 GitHub에서 main을 받는다. `--official`은 커밋하지 않은 코드 변경이 있으면 실행되지 않는다.
- 노트북 결과 폴더에 커밋하지 않은 정식 결과가 없는지 확인 (`git status bench/results`).
- Session Manager 플러그인: `winget install --id Amazon.SessionManagerPlugin -e`

## 1. EC2 켜기 (노트북 PowerShell)
```powershell
cd C:\Users\aanga\gh-archive-lakehouse
git checkout main; git pull
terraform -chdir=infra/terraform/main plan  -var create_bench_ec2=true -var auto_shutdown_minutes=360
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=true -var auto_shutdown_minutes=360
aws ssm start-session --target (terraform -chdir=infra/terraform/main output -raw bench_instance_id)
```
- `plan`에는 측정용 EC2·네트워크·역할만 추가돼야 한다.
- 자동 중지를 6시간(360분)으로 둔다. 모자라면 EC2 안에서 `sudo shutdown -h +120`처럼 다시 예약한다 (새 예약이 이전 것을 바꾼다).
  `shutdown -c`만 하면 예약이 사라진다. 확인: `sudo cat /run/systemd/shutdown/scheduled`
- 측정용 EC2가 켜진 동안 다른 `terraform apply`를 하지 않는다.

## 2. 준비 (EC2 안)
```bash
cd ~
git clone https://github.com/jiminRolandSong/gh-archive-lakehouse.git
cd gh-archive-lakehouse
git log --oneline -1                       # 노트북 main과 같은 커밋인지
bash bench/ec2/setup.sh 2>&1 | tee ~/setup.log
```
첫 줄의 인스턴스가 `m7i.xlarge`이고, 끝에 PG 설정 7개가 ADR-028 값과 같고("← 기대와 다름" 없음), 사본 8개(레이아웃 4 × S·M)와 힙·인덱스 적재 기록이 나오면 된다.

## 3. 측정 1회차·2회차 (EC2 안)
SSM 접속은 입력이 없으면 약 20분 뒤 끊기고, 그 창에서 돌던 명령도 함께 멈춘다 (2026-12-05에 겪음).
측정은 접속 창에서 떼어 내 백그라운드로 돌리고, 로그 파일로 진행을 본다.
```bash
export PYTHONUNBUFFERED=1
setsid nohup bash bench/ec2/run_round.sh r1 > ~/r1.log 2>&1 < /dev/null &
tail -f ~/r1.log                         # Ctrl+C로 보기만 멈춘다. 측정은 계속된다
ps aux | grep -c "[r]un_round"           # 0이면 끝
# 1회차가 끝난 뒤 같은 방법으로 r2
```
- 회차 끝의 정합성 검사가 "무효 0개"여야 한다 (E5: `duckdb/bronze_day`의 q4_label_usage도 같은 줄에 나온다). 불일치면 멈춘다 → 로그를 노트북으로 옮겨 원인을 본다.
- 두 회차 사이에 아무것도 바꾸지 않는다.

## 4. 재현성 판정 (EC2 안)
```bash
source bench/ec2/env.sh
python bench/check_repro.py data/rounds/r1.txt data/rounds/r2.txt --write bench/results | tee ~/repro.log
```
실패한 칸이 있어도 다시 돌려서 덮지 않는다. 리포트가 판정 파일을 읽어 "불안정"으로 표시한다 (ADR-030 결정 1).

## 5. PG 기본값과 실행 계획 (EC2 안)
```bash
setsid nohup bash bench/ec2/pg_default.sh > ~/pg_default.log 2>&1 < /dev/null &
```
끝에 ADR-028 설정으로 되돌린 값이 출력된다.

## 6. 근거 기록 (EC2 안)
```bash
setsid nohup bash bench/ec2/evidence.sh > ~/evidence.log 2>&1 < /dev/null &
```

## 7. 로컬 vs S3 (EC2 안)
```bash
setsid nohup bash bench/ec2/s3_compare.sh > ~/s3_compare.log 2>&1 < /dev/null &
```
끝의 정합성 검사에 `duckdb/silver_day/s3`가 다른 실행과 같은 답(match)으로 나와야 한다.

## 8. 결과 올리기와 EC2 지우기
먼저 노트북 PowerShell에서 버킷 이름을 확인한다 (EC2 안에서는 `terraform output`을 쓸 수 없다. 저장소에 적지 않는다):
```powershell
terraform -chdir=infra/terraform/main output -raw lake_bucket
```
EC2 안 (위 값을 넣는다):
```bash
export LAKE_BUCKET=<위에서 나온 이름>
aws s3 cp bench/results/ s3://$LAKE_BUCKET/bench-results/ --recursive --exclude "snowflake_native_*"
aws s3 cp ~/ s3://$LAKE_BUCKET/bench-results/logs/ --recursive --exclude "*" --include "*.log"
```
노트북 PowerShell:
```powershell
aws s3 sync s3://<LAKE_BUCKET>/bench-results/ bench/results/ --exclude "logs/*"
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=false   # 인스턴스·디스크·네트워크 삭제
```
노트북의 `<LAKE_BUCKET>`도 같은 이름이다.
그다음 에이전트가 노트북의 새 결과 파일을 가져와 커밋하고 `make report`로 5단계 표·그래프를 만든다.
