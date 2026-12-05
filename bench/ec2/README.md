# 측정용 EC2에서 재현성 검증 (4단계 PR 9, ADR-017·028·029)

M 규모 정식 측정을 **같은 설정으로 두 번** 돌려 중앙값 차이가 임계값(로컬 5%, Athena 15%, 짧은 쿼리 예외) 안인지 본다.
여기서 만든 결과가 `bench/results/`에 처음 남는 정식 결과다.

예상: EC2 켜 둔 시간 2~3시간, 비용 1달러 안팎 (EC2 약 0.6달러 + Athena M 2회 약 0.15달러 + 디스크).
가장 오래 걸리는 것은 PostgreSQL(힙·인덱스 × Q1~Q3, 콜드는 매번 재시작)이다.

## 0. 전날까지 (노트북)
- 이 브랜치의 코드를 커밋·push한다. EC2는 GitHub에서 이 브랜치를 받는다. `--official`은 커밋하지 않은 코드 변경이 있으면 실행되지 않는다.
- Session Manager 플러그인: `winget install --id Amazon.SessionManagerPlugin -e`

## 1. EC2 켜기 (노트북 PowerShell)
```powershell
cd C:\Users\aanga\gh-archive-lakehouse
terraform -chdir=infra/terraform/main plan -var create_bench_ec2=true    # 측정용 EC2·네트워크·역할만 추가되는지 확인
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=true
aws ssm start-session --target (terraform -chdir=infra/terraform/main output -raw bench_instance_id)
```
- 부팅 3시간 뒤 자동으로 **중지**된다 (디스크는 남는다). 연장은 한 줄로: `sudo shutdown -h +120` (새 예약이 이전 예약을 바꾼다).
  `shutdown -c`만 하면 예약이 사라진다. 확인: `sudo cat /run/systemd/shutdown/scheduled`
- 측정용 EC2가 켜진 동안 다른 `terraform apply`를 하지 않는다.

## 2. 준비 (EC2 안, 15~20분)
```bash
cd ~
git clone -b phase4-pr9-repro-ec2 https://github.com/jiminRolandSong/gh-archive-lakehouse.git
cd gh-archive-lakehouse
bash bench/ec2/setup.sh 2>&1 | tee ~/setup.log
```
첫 줄의 인스턴스가 `m7i.xlarge`인지 본다. 끝에 PG 설정 7개가 ADR-028 값과 같고("← 기대와 다름" 없음) 힙·인덱스 적재 기록이 나오면 된다.

## 3. 측정 1회차·2회차 (EC2 안, 회차당 약 45분)
SSM 접속은 입력이 없으면 약 20분 뒤 끊기고, 그 창에서 돌던 측정도 함께 멈춘다 (2026-12-05 1회차에서 겪음).
측정은 접속 창에서 떼어 내 백그라운드로 돌리고, 로그 파일로 진행을 본다.
```bash
export PYTHONUNBUFFERED=1
setsid nohup bash bench/ec2/run_round.sh r1 > ~/r1.log 2>&1 < /dev/null &
tail -f ~/r1.log                         # Ctrl+C로 보기만 멈춘다. 측정은 계속된다
ps aux | grep -c "[r]un_round"           # 0이면 끝
# 1회차가 끝난 뒤 같은 방법으로 r2
```
- 회차 끝의 정합성 검사가 "무효 0개"여야 한다. 불일치면 멈춘다 → 로그를 노트북으로 옮겨 원인을 본다.
- 두 회차 사이에 아무것도 바꾸지 않는다.

## 4. 재현성 판정 (EC2 안)
```bash
source bench/ec2/env.sh
python bench/check_repro.py data/rounds/r1.txt data/rounds/r2.txt --write bench/results | tee ~/repro.log
```
실패한 칸이 있어도 다시 돌려서 덮지 않는다. 판정 파일과 함께 원인을 조사한다 (ADR-028 결정 2).

## 5. PG 기본값 Q1 기록 (EC2 안, 약 10분)
```bash
setsid nohup bash bench/ec2/pg_default_q1.sh > ~/pg_default.log 2>&1 < /dev/null &
```

## 6. 결과 올리기와 EC2 지우기
EC2 안:
```bash
aws s3 cp bench/results/ s3://<LAKE_BUCKET>/bench-results/ --recursive --exclude "snowflake_native_*"
aws s3 cp ~/ s3://<LAKE_BUCKET>/bench-results/logs/ --recursive --exclude "*" --include "*.log"
```
노트북 PowerShell:
```powershell
aws s3 sync s3://<LAKE_BUCKET>/bench-results/ bench/results/ --exclude "logs/*"
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=false   # 인스턴스·디스크·네트워크 삭제
```
`<LAKE_BUCKET>`은 `terraform -chdir=infra/terraform/main output -raw lake_bucket` 값이다 (저장소에 적지 않는다).
결과 파일과 판정 파일을 커밋해 이 PR에 넣는다.
