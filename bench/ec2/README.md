# 측정용 EC2: 5단계 레이아웃 실험 + 6단계 엔진 비교 2차 (한 세션)

한국어 · [English](README.en.md)

ADR-017·028·029·030·031·033. 같은 설정으로 **세 회차**를 잰다. 1회차는 예열이라 판정과 표에 쓰지 않고, 2·3회차로 재현성을 판정하고, 표는 3회차를 쓴다 (ADR-033 결정 2).
1차(2026-12-06)에 쓴 절차는 git 커밋 `ffd386d`의 이 파일에 있다.

| 단계 | 무엇 | 예상 시간 |
|---|---|---|
| 준비 `setup.sh` | Python 환경, 사본(레이아웃 6개 × S·M, silver_day L), PG 설정, PG M·L 적재 | 약 1시간 |
| 1\~3회차 `run_round.sh` | DuckDB 레이아웃 6개 × S·M + silver_day L, Athena silver_day·silver_nopart × S·M + silver_day L, PG 힙·인덱스 × (M 전 쿼리, L Q1·Q5·Q6) | 회차마다 약 4시간 |
| 재현성 판정 `check_repro.py` | 2회차와 3회차 비교 | 1분 |
| 근거 `evidence.sh` | 파일 구조·DuckDB 프로파일, PG 실행 계획(EXPLAIN)과 칸 통계 | 30\~60분 |

- 합계 약 14\~15시간, 비용 약 5달러 (EC2와 디스크 약 3달러 + Athena 약 1.7달러). 1차 M 결과에서 어림한 값이라 틀릴 수 있다.
- 가장 오래 걸리는 것은 PG L이다. 쿼리 하나가 10분을 넘으면 멈추고 "10분 초과"로 적는다 (ADR-033 결정 8).
- 회차 셋, 판정, 근거 기록은 `run_session.sh`가 이어서 돌린다. 시작한 뒤에는 지켜보지 않아도 된다.

## 0. 전날까지 (노트북)
- **사전 등록 파일** `bench/preregistration/<세션 날짜>.md`가 main에 머지돼 있어야 한다 (ADR-033 결정 1).
- 측정에 쓸 코드가 **main에 머지**돼 있어야 한다. EC2는 GitHub에서 main을 받는다. `--official`은 커밋하지 않은 코드 변경이 있으면 실행되지 않는다.
- 2차 테이블이 모두 있어야 한다: `silver_day_rg24`·`silver_day_sorted` S·M, `silver_day` L.
- 노트북 결과 폴더에 커밋하지 않은 정식 결과가 없는지 확인 (`git status bench/results`).
- Session Manager 플러그인: `winget install --id Amazon.SessionManagerPlugin -e`

## 1. EC2 켜기 (노트북 PowerShell)
```powershell
cd C:\Users\aanga\gh-archive-lakehouse
git checkout main; git pull
terraform -chdir=infra/terraform/main plan  -var create_bench_ec2=true -var auto_shutdown_minutes=1080
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=true -var auto_shutdown_minutes=1080
terraform -chdir=infra/terraform/main output -raw lake_bucket        # 3번에서 쓴다. 저장소에 적지 않는다
aws ssm start-session --target (terraform -chdir=infra/terraform/main output -raw bench_instance_id)
```
- `plan`에는 측정용 EC2·네트워크·역할만 추가돼야 한다.
- 자동 중지를 18시간(1080분)으로 둔다. 모자라면 EC2 안에서 `sudo shutdown -h +120`처럼 다시 예약한다 (새 예약이 이전 것을 바꾼다).
  `shutdown -c`만 하면 예약이 사라진다. 확인: `sudo cat /run/systemd/shutdown/scheduled`
- 자동 중지는 멈추기만 한다. 디스크 요금은 7번에서 지울 때까지 나온다.
- 측정용 EC2가 켜진 동안 다른 `terraform apply`를 하지 않는다.

## 2. 준비 (EC2 안)
SSM 접속은 입력이 없으면 약 20분 뒤 끊기고, 그 창에서 돌던 명령도 함께 멈춘다 (2026-12-05에 겪음). 그래서 준비부터 백그라운드로 돌리고 로그로 본다.
```bash
cd ~
git clone https://github.com/jiminRolandSong/gh-archive-lakehouse.git
cd gh-archive-lakehouse
git log --oneline -1                       # 노트북 main과 같은 커밋인지
setsid nohup bash bench/ec2/setup.sh > ~/setup.log 2>&1 < /dev/null &
tail -f ~/setup.log                        # Ctrl+C는 보기만 멈춘다
```
확인할 것:
- 첫 줄의 인스턴스가 `m7i.xlarge`
- PG 설정 7개가 ADR-028 값과 같음 ("← 기대와 다름" 없음)
- 사본 13개(레이아웃 6개 × S·M, silver_day L)와 PG 적재 기록 4개(M·L × 힙·인덱스)
- "PG L 적재 중단"이 나왔으면 PG L만 빠진다 (스키마마다 60분을 넘거나 디스크가 모자랄 때). 나머지는 그대로 진행한다
- 마지막에 "준비 끝"

## 3. 측정 (EC2 안)
`<이름>`에 1번에서 본 버킷 이름을 넣고 실행한다.
```bash
export LAKE_BUCKET=<이름>
setsid nohup bash bench/ec2/run_session.sh > ~/session.log 2>&1 < /dev/null &
cat ~/session.log                          # 어느 단계인지
tail -f bench/results/ec2_session_*/r1.log # 회차 안의 진행
```
- 3회차 → 재현성 판정 → 근거 기록이 이어서 돈다. 단계마다 결과를 S3 `bench-results/`에 올리므로 도중에 멈춰도 그때까지의 결과는 남는다.
- 회차 끝의 정합성 검사에서 답이 다른 칸이 나오면 멈춘다. 다시 돌리지 말고 원인을 조사한다.
- 회차 사이에 아무것도 바꾸지 않는다.

## 4. 끝났는지 확인 (EC2 안)
```bash
cat ~/session.log                          # 마지막 줄이 "끝"
```
"재현성 실패 칸 있음"은 멈출 이유가 아니다. 실패한 칸을 다시 돌려서 덮지 않는다. 리포트가 판정 파일을 읽어 "불안정"으로 표시한다 (ADR-030 결정 1).

## 5. 결과 받기 (노트북 PowerShell)
```powershell
$bucket = terraform -chdir=infra/terraform/main output -raw lake_bucket
$pick = @("--exclude", "*", "--include", "*<시작 날짜>*", "--include", "*<끝난 날짜>*", "--exclude", "logs/*")   # UTC, 예: 20261225와 20261226
aws s3 sync s3://$bucket/bench-results/ bench/results/ $pick --dryrun   # 이번 세션 파일만 나오는지 먼저 본다
aws s3 sync s3://$bucket/bench-results/ bench/results/ $pick
git status --short bench/results           # 기존 파일이 바뀐 것(M)이 없어야 한다
```
날짜로 고르지 않으면 지난 결과까지 다시 받으려고 한다. Windows의 git은 줄바꿈을 바꿔 두어서 같은 내용도 크기가 다르기 때문이다 (2026-12-26에 확인).

## 6. 리포트
에이전트가 새 결과 파일을 커밋하고 표와 그래프를 만든다. 1차 리포트를 덮지 않게 다른 폴더에 쓴다.
```bash
S=bench/results/ec2_session_<날짜>
make report ARGS="--since <1회차 첫 run_id> --rounds $S/r2.txt $S/r3.txt --out bench/report/output/second_round"
```

## 7. EC2 지우기 (노트북 PowerShell)
5번에서 결과를 받은 것을 확인한 뒤에 한다.
```powershell
terraform -chdir=infra/terraform/main apply -var create_bench_ec2=false   # 인스턴스·디스크·네트워크 삭제
```
