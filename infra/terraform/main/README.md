# 운영 리소스 Terraform (ADR-020)

state는 `bootstrap/`이 만든 S3 버킷에 두고 S3 네이티브 잠금(`use_lockfile`)을 쓴다.

## 만드는 것 / 가져오는 것

| 리소스 | 방법 | 비용 |
|---|---|---|
| raw 버킷 `gh-archive-raw-<계정 ID>` + 공개 차단 + 암호화 | **import** (현재 설정 그대로. 버전 관리·수명 주기 없음) | 기존과 같음 |
| lake 버킷 `gh-archive-lake-<계정 ID>` | 새로 만듦. `warehouse/`(Iceberg), `athena-results/`(7일 뒤 삭제) | 저장량 GB × $0.023/월 |
| Glue DB `gh_archive_raw`, `_bronze`, `_silver`, `_gold` | 새로 만듦 | 0 |
| Athena 외부 테이블 `gh_archive_raw.raw_events` (파티션 프로젝션) | 새로 만듦 (ADR-022) | 0 |
| Athena workgroup `gh-archive` | 새로 만듦. 쿼리당 스캔 상한 10GB, 설정 강제 | 쿼리당 스캔 TB × $5 |
| Budgets `gh-archive-monthly` (월 20달러) | 새로 만듦 | 0 |
| GitHub OIDC 발급처 + CI 역할 `gh-archive-ci` | 새로 만듦. main·PR에서만 빌림, plan 읽기 권한만 | 0 |
| 매시 수집 일정 `gh-archive-hourly` (EventBridge Scheduler) | **import**. 매시 15분(UTC), 대상은 아래 새 Lambda와 Terraform 역할 `gh-archive-ingest-scheduler` | 0 |
| 수집 Lambda `gh-archive-raw-ingest` (zip, arm64, 512MB) + 실행 역할 + 로그 그룹(30일) | 새로 만듦. raw 버킷 `raw/`에 쓰기만, 실패 시 2회 재시도 | 월 1달러 미만 (하루 24회) |
| 실패 알림: 알람 `gh-archive-ingest-failed` → SNS `gh-archive-ingest-alerts` → 이메일 | 새로 만듦. 한 시간에 오류 3번(재시도까지 실패)이면 메일. apply 뒤 확인 메일의 링크를 눌러야 함 | 0 |
| 수집 멈춤 알림: 알람 `gh-archive-ingest-stopped` → 같은 SNS → 이메일 | 새로 만듦. Lambda 실행이 3시간 연속 0번이면 메일, 다시 실행되면 한 번 더 메일 (ADR-002 개정) | 월 $0.1 이하 |
| 매일 작업 네트워크: VPC `10.40.0.0/16`, 사설 서브넷 2개, S3 게이트웨이 엔드포인트 | 새로 만듦 (ADR-003) | 0 |
| NAT 인스턴스 t4g.nano + 공인 IPv4 + gp3 8GB, 자동 복구·재부팅 알람 | 새로 만듦. 인바운드는 VPC 안에서만 | 월 약 $7 (항상 켜짐) |
| MWAA 실행 역할 `gh-archive-pipeline-mwaa`, 코드 버킷 `gh-archive-mwaa-<계정 ID>`(버전 관리, 옛 버전 30일) | 새로 만듦 | 0 |
| 매일 작업 워크플로 `gh-archive-daily` (CloudFormation 스택, 매일 03:30 UTC) + 로그 그룹(30일) | 새로 만듦. **코드 zip을 먼저 버킷에 올려야 plan이 된다** (`orchestration/mwaa/README.md`) | 하루 몇 분, 월 $1 미만 |
| 매일 작업 알림: 실패·시간 초과 이벤트 → SNS 메일, 26시간 성공 없음 알람 `gh-archive-daily-missed` | 새로 만듦 (ADR-024). SNS 주제 정책에 EventBridge 발행 추가 | 0 |
| 인사이트: 실행 역할에 SSM 파라미터 `/gh-archive/anthropic-api-key` 읽기·복호화, 워크플로 환경 변수 `CLAUDE_MODEL`(변수 `claude_model`) | 권한만 만듦. **키 값은 사람이 CLI로 넣는다** (ADR-025) | Claude API 월 1달러 미만 |
| Streamlit 읽기 전용 IAM 사용자 `gh-archive-streamlit` (lake 버킷 `exports/*` 읽기만) | 새로 만듦. **접근 키는 사람이 CLI로 만든다** (ADR-026) | 0 |
| Grafana Cloud 읽기 역할 `gh-archive-grafana` + Athena workgroup `gh-archive-grafana` (쿼리당 100MB) | 새로 만듦. Grafana의 AWS 계정이 외부 ID로 빌린다, 접근 키 없음 (ADR-036) | 대시보드를 한 번 열 때 $0.002 미만 |
| CloudWatch 대시보드 `gh-archive` | 새로 만듦. 알람·매일 작업·수집 Lambda·Athena 스캔·NAT·작업 결과 로그 | 0 (대시보드 3개까지 무료) |
| 측정용 EC2 m7i.xlarge + gp3 100GB, 전용 VPC (`create_bench_ec2 = true`일 때만) | 새로 만듦. SSM 접속, 인바운드 없음, 3시간 뒤 자동 중지 | 켜 둔 시간 × $0.2016 + 디스크 |

v1 Lambda `gh-archive-ingestion`은 가져오지 않는다 (비밀값이 state에 남음, ADR-020 §2). 새 Lambda로 대체했고, 2026-11-29에 지웠다 (ADR-027).

## 사용법 (사람이 실행, PowerShell, 저장소 루트)

```powershell
Copy-Item infra/terraform/main/backend.hcl.example infra/terraform/main/backend.hcl
Copy-Item infra/terraform/main/terraform.tfvars.example infra/terraform/main/terraform.tfvars
# 두 파일을 메모장으로 열어 계정 ID와 이메일을 채운다 (둘 다 gitignore)

terraform "-chdir=infra/terraform/main" init "-backend-config=backend.hcl"
terraform "-chdir=infra/terraform/main" fmt -check
terraform "-chdir=infra/terraform/main" validate
terraform "-chdir=infra/terraform/main" plan
terraform "-chdir=infra/terraform/main" apply
```

## 측정할 때 (ADR-017)

```powershell
terraform "-chdir=infra/terraform/main" apply "-var=create_bench_ec2=true"
terraform "-chdir=infra/terraform/main" output bench_connect_command
# 측정이 끝나면 EC2·디스크·VPC를 지운다 (버킷·Glue·workgroup은 그대로)
terraform "-chdir=infra/terraform/main" apply "-var=create_bench_ec2=false"
```

## plan에서 확인할 것

- raw 버킷 리소스 3개는 **import**로 나와야 한다. **destroy나 replace가 하나라도 있으면 apply하지 않는다.**
- raw 버킷의 변경은 태그 추가(default_tags) 정도만 허용한다.
- import 블록은 import가 끝난 뒤에도 남겨 둔다. 이미 state에 있으면 아무 일도 하지 않는다.
