# ADR-020: 2단계 Terraform 기준 (state 저장, 기존 리소스 가져오기 범위)

한국어 · [English](020-phase2-terraform-baseline.en.md)

- 상태: 승인 (2026-11-28)
- 관련: ADR-002 (수집), ADR-017 (측정용 EC2), ADR-018 (스파이크 Terraform), ADR-019 (새 저장소·공유 리소스), CLAUDE.md §6

## 배경
2단계에서 운영 리소스를 Terraform으로 옮긴다. 시작 전에 정할 것이 세 가지 있었다.
1. state를 어디에 두고 어떻게 잠글지
2. 기존 리소스(Lambda, EventBridge 규칙, raw 버킷) 중 무엇을 가져올지(import)
3. 리전 (설계 §8 "Lambda 리전")

2026-11-28 확인한 기존 리소스 상태 (읽기 전용 명령):

| 리소스 | 상태 |
|---|---|
| Terraform | v1.17.2 |
| Lambda `gh-archive-ingestion` (us-east-1) | 컨테이너 이미지(ECR `gh-archive-ingestion`), 600초, 1024MB, x86_64. 환경 변수에 Snowflake 비밀번호 포함 |
| raw 버킷 | 버전 관리 꺼짐(설정한 적 없음), SSE-S3(AES256), 공개 차단 4개 모두 켜짐, 수명 주기 규칙 없음 |
| 매시 수집 일정 | EventBridge **규칙**이 아니라 **EventBridge Scheduler 일정** `gh-archive-hourly` (그룹 `default`, DISABLED). Scheduler는 실행 역할로 Lambda를 호출해서 Lambda 리소스 정책이 없다 (`get-policy` → 없음). EventBridge 규칙(`list-rules`)은 0개 |
| ECR | `gh-archive-ingestion` 외 저장소 2개는 다른 프로젝트 것이라 관리하지 않는다 |

## 결정

### 1. state = S3 버킷 + S3 네이티브 잠금
- `infra/terraform/bootstrap/`(로컬 state)이 state 버킷 `gh-archive-tfstate-<계정 ID>`를 한 번 만든다. 버전 관리, SSE-S3, 공개 차단, HTTPS만 허용, 이전 버전 90일 보관, `prevent_destroy`.
- `infra/terraform/main/`은 `backend "s3"`에 `use_lockfile = true`로 잠근다 (Terraform 1.10+). DynamoDB 잠금 테이블은 만들지 않는다.
- 버킷 이름(계정 ID 포함)은 공개 저장소에 쓰지 않는다. `terraform init -backend-config=backend.hcl`로 넘기고 `backend.hcl`은 gitignore한다.

### 2. 기존 Lambda는 2단계에서 가져오지 않는다
- Lambda를 import하면 환경 변수(`SNOWFLAKE_PASSWORD` 포함)가 state에 평문으로 저장된다. 버킷을 암호화해도 state를 읽을 수 있는 사람(CI 역할 포함)에게는 보인다.
- 대신 **3단계에서 Snowflake 코드를 뺀 새 Lambda를 Terraform으로 만든다.** 비밀값이 없는 Lambda라 state 문제가 없다. 배포 시점은 ADR-019 그대로 Snowflake 기준값 측정 뒤다.
- 그때까지 기존 Lambda는 v1 리소스로 그대로 둔다. Lambda 정보를 조회할 때는 `--query`로 칸을 골라 환경 변수가 출력되지 않게 한다.
- 이 결정으로 ADR-002 "후속 작업"과 ADR-019 표의 "2단계에서 Lambda를 import" 부분을 대체한다.

### 3. 2단계에서 가져오는 것과 새로 만드는 것
| 대상 | 방법 | PR |
|---|---|---|
| state 버킷 | bootstrap에서 새로 만듦 | 1 |
| raw 버킷 | import. **현재 설정 그대로** 코드로 옮긴다 (버전 관리 끔, AES256, 공개 차단, 수명 주기 없음) | 2 |
| lake 버킷(Iceberg·Athena 결과), Glue DB, Athena workgroup(쿼리당 스캔 상한), Budgets 월 20달러 | 새로 만듦 | 2 |
| 측정용 EC2 (`create_bench_ec2` 스위치) | 스파이크 코드 재사용, `spike/` 삭제 | 3 |
| 기존 Scheduler 일정 `gh-archive-hourly`와 실행 역할 | import, **꺼진 상태 유지** (켜는 건 3단계) | 4 |
| GitHub OIDC 발급처 + CI 역할 `gh-archive-ci` | 새로 만듦 (plan 읽기 전용, §5) | 5 |
| MWAA용 사설 VPC·NAT 인스턴스 | 3단계에서 만듦 (켜 두면 고정비) | — |

- raw 버킷 버전 관리를 켜지 않는 이유: Lambda와 `backfill.py`는 같은 키에 덮어쓴다(멱등, ADR-002). 버전 관리를 켜면 덮어쓸 때마다 옛 사본이 남아 저장 요금만 늘고, 원본은 GH Archive에서 언제든 다시 받을 수 있다.

### 4. 리전 = us-east-1 유지
- raw 버킷, Lambda, 측정용 EC2가 모두 us-east-1이다. 같은 리전이어야 S3 → EC2 전송 요금이 0이다 (ADR-017). 서울로 옮기면 7월 raw 데이터를 복사해야 하고 얻는 것이 없다.

### 5. CI = GitHub Actions + OIDC, plan은 잠금 없이 읽기만 (2026-11-28 추가, PR 5)
- GitHub Actions는 액세스 키 없이 OIDC로 역할 `gh-archive-ci`를 빌린다. 이 저장소의 main push와 PR에서만 빌릴 수 있다. 신뢰 규칙은 토큰 `sub`의 ID 포함 형식(`repo:jiminRolandSong@124591008/gh-archive-lakehouse@1467174701:pull_request`)으로 맞춘다. 이름만 쓴 형식으로는 거절됐다 (2026-11-28 CloudTrail 확인). 워크플로는 세션 태그를 끈다(`role-skip-session-tagging`).
- 역할 권한은 `terraform plan`에 필요한 읽기뿐이다. raw·lake 버킷은 설정만 읽고 객체는 읽지 않는다. state 버킷은 `main/terraform.tfstate` 읽기만 한다.
- plan은 `-lock=false`로 돌린다. 처음 계획은 "state 잠금 파일 쓰기" 권한을 주는 것이었지만, plan은 아무것도 바꾸지 않으므로 잠글 이유가 없고 역할을 완전히 읽기 전용으로 둘 수 있다. apply가 도는 중에 plan이 돌면 결과가 잠시 어긋날 수 있지만, 다음 실행에서 바로잡힌다.
- 계정 ID와 예산 이메일은 GitHub Secrets(`AWS_ACCOUNT_ID`, `BUDGET_EMAIL`)로 넘긴다. Secret 값은 로그에서 가려진다.
- ruff는 v1에서 수정 없이 가져온 파이썬 파일 6개를 3단계 재작성 전까지 제외한다 (`pyproject.toml`). sqlfluff는 v1 dbt 모델이 Snowflake 문법이라 3단계에서 붙인다.
- 리소스를 추가하면 CI 역할에도 읽기 권한을 추가해야 plan이 통과한다.

## 검토한 선택지
| 안 | 탈락 이유 |
|---|---|
| CI에 장기 액세스 키를 Secret으로 저장 | 만료되지 않는 키가 새면 계속 쓸 수 있다. OIDC는 1시간짜리 임시 자격이다 |
| state를 로컬에 둠 | CI(`terraform plan`)가 state를 읽을 수 없다 |
| S3 + DynamoDB 잠금 | 1.10부터 S3 네이티브 잠금이 있어 테이블이 하나 더 필요 없다 (DynamoDB 잠금은 폐기 예정) |
| 기존 Lambda를 import하고 `lifecycle { ignore_changes = [environment] }` | `ignore_changes`를 써도 state에는 환경 변수 값이 저장된다 |
| 기존 Lambda를 import하기 전에 비밀번호를 Secrets Manager로 옮김 | v1 코드를 고쳐야 한다 (ADR-019: v1 수정 금지). 3단계에 어차피 Snowflake 코드를 지운다 |
