# ADR-003: 변환 오케스트레이션 = MWAA Serverless + 사설 VPC + NAT 인스턴스

한국어 · [English](003-transform-orchestration-mwaa-serverless.en.md)

- 상태: **승인 (2026-11-28)**. 조건: NAT 인스턴스 경로는 3단계에서 실제 작업으로 확인한다. 안 되면 GitHub Actions로 전환한다.
- 이력: 2026-11-16 제안 (스파이크 통과 조건부) → ADR-015에 따라 하루 1회로 변경, 대안을 GitHub Actions로 확정 → 2026-11-28 스파이크 결과로 네트워크 구성 추가 후 승인

## 배경
- dbt 변환(Athena 대상)을 노트북과 무관하게 정기적으로 실행해야 한다.
- 검토한 선택지: A 로컬 Airflow 유지 / B GitHub Actions 예약 실행 / C MWAA Serverless / D EC2에 docker compose 올리기 / Step Functions / (스파이크 후 추가) EventBridge + ECS Fargate
- Airflow를 유지하면서 AWS 안에서 상시 운영하고 싶어서 C를 택했다.

## 실행 주기
- **하루 1회**: dbt build(증분) → OPTIMIZE(어제 파티션) → VACUUM(7일) → Claude 인사이트 (ADR-015)

## 스파이크 결과 (2026-11-28, `docs/spike/phase1-results.md` "#1~3 상세")

| 통과 기준 | 결과 |
|---|---|
| 1. dbt-core + dbt-athena가 코드 250MB 안 | **됨.** zip 28MB(비압축 106MB). pip 그대로는 280MB라 실험용 파서 바이너리(145MB)·stub·사전 설치 패키지를 뺀다 |
| 2. 인터넷 없이 Athena·Glue·S3 호출 | **기본 네트워크로는 안 됨** (S3·STS만 닿고 Athena·Glue는 연결 타임아웃). **사설 VPC + 인터페이스 엔드포인트로 됨** |
| 3. `dbt deps` 없이 dbt_utils 포함 실행 | **됨.** 워커에서 `dbt build` PASS 4 (Iceberg 모델 165,773행 22.4초 + 테스트 3개) |
| 4. 실패 시 재시도와 알림 | 재시도는 동작 확인 (`up_for_retry`). **알림은 미확인 → 3단계** |
| 5. 월 비용이 예상 범위 안 | **빗나감.** 태스크 요금은 작지만 네트워크 고정비가 생긴다 (아래) |

## 결정
1. **MWAA Serverless로 하루 1회 워크플로를 돌린다.** 워크플로는 YAML(dag-factory 형식), 코드는 zip으로 넘긴다.
2. **워커는 사설 VPC에 띄우고, 인터넷 경로는 NAT 인스턴스 1대로 만든다.**
   - 인사이트 단계가 Claude API(외부 인터넷)를 부르므로 엔드포인트만으로는 부족하다. NAT 하나로 Athena·Glue·STS와 인터넷을 함께 해결한다.
   - S3는 무료 게이트웨이 엔드포인트로 둔다 (NAT 데이터 요금 절약).
   - 인터페이스 엔드포인트는 두지 않는다 (6개 × 2 AZ면 월 약 $88).
   - 문서는 AZ마다 NAT 장치를 권장하지만, 하루 1회 배치라 NAT 1대로 둔다. NAT가 죽으면 그날 작업이 실패하고 재시도·알림으로 드러난다.
3. **dbt는 PythonOperator → 하위 프로세스로 실행한다.** 사전 설치된 protobuf 4.25.8이 번들보다 우선이라, 작업 프로세스 안에서 dbt(protobuf 6 필요)를 부르면 실패한다. 하위 프로세스에 `PYTHONPATH=<번들>`을 준다.

## 워커 환경 제약 (스파이크에서 확인, 구현 때 지킬 것)
- `/tmp`는 쓰기 거부. 쓸 수 있는 곳: `/usr/local/airflow/dags`(코드가 풀리는 곳), `/var/tmp`, `/dev/shm`. dbt 작업 폴더는 원본 프로젝트와 겹치지 않는 하위 폴더를 쓴다.
- 사전 설치: Airflow 3.0.6, protobuf 4.25.8, pydantic 2.11.7, boto3 1.43.1, Python 3.12. 같은 패키지를 번들해도 사전 설치본이 우선한다.
- YAML: `execution_timeout`은 정수 불가(timedelta 요구), `catchup`은 무시된다. 코드를 바꾸면 S3 업로드만으로는 반영되지 않고 `update-workflow`가 필요하다.
- dbt-athena: Iceberg 테이블은 고유 경로가 필요하다 → `s3_data_naming: schema_table_unique`.
- us-east-1의 `use1-az3`는 지원하지 않는다. 새로 만든 엔드포인트·경로는 몇 분간 응답하지 않을 수 있다.

## 예상 비용 (us-east-1, 대략값, 3단계에서 실측 후 갱신)

| 항목 | 월 |
|---|---|
| NAT 인스턴스 (t4g.nano + 공인 IPv4 + 디스크) | 약 $7 |
| MWAA 태스크 (하루 4개, 각 1~5분) | $1 미만 |
| S3 게이트웨이 엔드포인트, VPC | 무료 |
| **합계** | **약 $8** |

비교한 다른 구성: 인터페이스 엔드포인트만(인사이트 불가) 약 $44~88, NAT 게이트웨이 약 $33 + 데이터, EventBridge + Fargate 약 $1 이하, GitHub Actions $0.
VPC와 NAT는 같은 계정·리전의 다른 워크플로·프로젝트가 함께 쓸 수 있다.

## 감수하는 것
- 가장 싼 선택지(GitHub Actions, Fargate)보다 월 $7~8 더 든다. Airflow로 오케스트레이션하는 구성을 AWS 안에 유지하는 값으로 받아들인다.
- NAT 인스턴스는 직접 관리한다 (OS 패치, 장애 시 교체). 3단계 Terraform에서 자동 복구(Auto Scaling 그룹 1대 등)를 검토한다.

## 3단계에서 확인할 것
1. NAT 인스턴스 경로로 Athena·Glue·S3와 Claude API 호출이 되는가
2. 실패 알림 (작업 실패 → 이메일 등)
3. 월 비용 실측

**이 중 1이 안 되면 GitHub Actions로 전환한다** (OIDC로 AWS 접근, Airflow는 로컬 개발·백필 용도로만).

## 탈락
- Step Functions: 자체적으로 dbt를 실행하지 못해 실행할 곳(ECS 또는 Lambda)이 하나 더 필요하다.
- 인터페이스 엔드포인트만 쓰는 구성: 인사이트 단계에 인터넷이 없다.
- NAT 게이트웨이: NAT 인스턴스보다 월 $25 이상 비싸다. 하루 1회 배치에 관리형 가용성까지는 필요 없다.

## 구현 (2026-11-29, phase 3 PR 5)
- 네트워크 `infra/terraform/main/pipeline_network.tf`: VPC `10.40.0.0/16`(측정용 EC2 VPC와 별개), 공개 서브넷 1개(NAT), 사설 서브넷 2개(`use1-az3` 제외), 사설 라우트 기본 경로 → NAT 인스턴스 네트워크 카드, S3 게이트웨이 엔드포인트. 인터페이스 엔드포인트 없음.
- NAT 인스턴스: t4g.nano, Amazon Linux 2023 arm64, `source_dest_check = false`, 부팅 시 공인 IPv4(탄력적 IP는 첫 부팅에 늦게 붙어 쓰지 않음). `nat_user_data.sh`가 패킷 전달과 MASQUERADE를 켜고 저장한다. **t4g.nano(512MB)에서 dnf가 메모리 부족으로 죽어(첫 배포에서 확인) 스왑 1GB를 먼저 만든다** (t4g.micro로 키우는 대신, 월 약 $3 차이). SSH·인바운드 인터넷 포트 없음, IMDSv2만. AMI는 만들 때 고르고 이후 바뀌어도 교체하지 않는다(`ignore_changes`).
- **NAT 복구 (결정):** CloudWatch 알람 2개. 시스템 상태 점검 실패 → 자동 복구(같은 인스턴스·IP·네트워크 카드로 다른 호스트), 인스턴스 상태 점검 실패 → 자동 재부팅. 둘 다 수집 실패 알림과 같은 SNS 주제로 메일. 탈락: Auto Scaling 그룹 1대(교체마다 라우트가 새 인스턴스를 가리키게 하는 장치가 필요해 복잡).
- 실행 역할 `gh-archive-pipeline-mwaa` (`pipeline_mwaa.tf`): 로그, VPC 네트워크 카드, 코드 버킷 읽기, raw 읽기, lake 읽기·쓰기·지우기(VACUUM), Athena(`gh-archive` workgroup), Glue(`gh_archive_*` DB만).
- 코드 버킷 `gh-archive-mwaa-<계정 ID>`: MWAA Serverless가 정의·코드 버킷에 버전 관리를 요구한다. lake 버킷은 버전 관리를 끄므로 따로 둔다. 옛 버전은 30일 뒤 삭제.
- **확인 1번 통과 (2026-11-29):** `orchestration/mwaa/check_network.py` 워크플로를 사설 서브넷 2개 + NAT 인스턴스로 실행. STS 0.03초, S3(게이트웨이 엔드포인트) 0.04초, Glue `silver_events` 0.14초, Athena `select 1` 실행·결과 쓰기 1.16초, Claude API(`api.anthropic.com`, 404 = 닿음) 0.04초, PyPI 200. 작업 9초, 상태 SUCCESS. → **MWAA Serverless로 진행 (GitHub Actions 전환 없음).**
  - 첫 시도는 NAT 인스턴스 설정이 메모리 부족으로 실패해 워커가 로그조차 못 보냈다 (CloudWatch Logs도 NAT로 나간다). 스왑을 넣고 NAT를 다시 만든 뒤 통과.
  - 남은 확인: 2번 실패 알림, 3번 월 비용 실측 (PR 6 이후).
- 매일 워크플로(phase 3 PR 6): Terraform `aws_cloudformation_stack`으로 `AWS::MWAAServerless::Workflow`를 만든다. 작업 구성, 배포, 실패 알림은 ADR-024.
