# EC2 스파이크 (#10 PG 적재, #11 콜드 상태, silver "너무 작음" ②)

측정용 EC2(m7i.xlarge, ADR-017)를 `infra/terraform/spike`로 잠깐 띄워 실행한다. 부팅 3시간 뒤 자동으로 중지된다.
이 결과는 스파이크용 확인이다. `bench/results/`에는 남기지 않는다.

## 노트북 준비 (한 번만)
- Session Manager 플러그인: `winget install --id Amazon.SessionManagerPlugin -e` (설치 후 PowerShell 새로 열기)

## 순서
이 폴더의 스크립트가 GitHub에 push된 뒤에 실행한다 (EC2가 공개 저장소에서 받는다).
```powershell
cd infra\terraform\spike
terraform apply -var create_ec2=true
terraform output bench_connect_command     # 출력된 명령으로 접속
```
EC2 안에서 (ssm-user):
```bash
git clone --depth 1 https://github.com/jiminRolandSong/gh-archive-lakehouse.git ~/spike/gh-archive-lakehouse
cd ~/spike
S=gh-archive-lakehouse/bench/spike/ec2
RAW_BUCKET=<raw 버킷> bash $S/setup.sh 2>&1 | tee setup.log
bash $S/pg_load.sh 2>&1 | tee pg_load.log
bash $S/cache_check.sh 2>&1 | tee cache_check.log
```
세 로그를 노트북으로 옮겨 붙인다. 끝나면 노트북에서 EC2만 내린다:
```powershell
terraform apply -var create_ec2=false
```

## silver "너무 작음" 기준 ② (M 규모, 2026-11-28 추가)
설계 §5: silver L이 메모리보다 훨씬 작고(①, 충족) **M에서 엔진 간 시간 차이가 측정 오차 수준**이면(②) "너무 작음"이다.
`m_check.sh`가 M(07-20\~26) raw 168개를 받아 bronze·silver Parquet(M 크기표)을 만들고, PostgreSQL에 적재한 뒤,
임시 Q1\~Q3(`bench/spike/sql/m_check/`, v1 마트 로직, 4단계 동결 전)를 DuckDB·PG로 콜드 3회·웜 3회씩 실행한다.
두 엔진의 결과(요약값 한 행)가 같은지도 확인한다.

EC2 안에서 (setup.sh 실행 뒤):
```bash
cd ~/spike
S=gh-archive-lakehouse/bench/spike/ec2
RAW_BUCKET=<raw 버킷> bash $S/m_check.sh 2>&1 | tee m_check.log
```
`m_check.log`의 요약 줄(`q1_trending: duckdb cold ...`)과 `measure_m.json`을 노트북으로 옮긴다.
