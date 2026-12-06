# ADR-018: 1단계 AWS 스파이크는 임시 Terraform으로 한다

한국어 · [English](018-spike-terraform.en.md)

- 상태: 승인 (2026-11-22)
- 관련: CLAUDE.md §6 ("클라우드 리소스는 Terraform으로만"), 설계 §7 #1~3·6·7·10·11·12, ADR-017

## 문제
1단계 스파이크 중 AWS가 필요한 항목(MWAA Serverless, Athena MERGE·OPTIMIZE, CTAS 정렬, S3 raw 확인, EC2 콜드 상태)이 있다. 그런데 리소스는 Terraform으로만 만들어야 하고, Terraform은 2단계 작업이라 순서가 서로 막힌다.

## 결정
- 1단계에서 `infra/terraform/spike/`에 **스파이크용 최소 Terraform**을 만든다.
  - 범위: 스파이크에 필요한 것만. S3 버킷(또는 기존 버킷 참조), Glue DB, Athena workgroup(쿼리당 스캔 상한), 측정용 EC2(ADR-017 사양), 필요한 IAM, MWAA Serverless 확인용 리소스.
  - 확인이 끝나면 `terraform destroy`한다. 기존 운영 리소스(Lambda, EventBridge, raw 버킷)는 건드리지 않는다.
- 2단계 정식 Terraform을 쓸 때 재사용할 수 있는 부분은 옮겨 가고, `spike/`는 지운다.
  - 완료 (2026-11-28, 2단계 PR 3): EC2·네트워크·user data를 `infra/terraform/main/`(`create_bench_ec2`)으로 옮기고 `spike/` 삭제. MWAA 확인용 코드는 3단계에서 다시 쓴다 (git 이력에 남아 있음).
- `apply`/`destroy`는 사람이 실행한다 (CLAUDE.md §6).

## 검토한 선택지
| 안 | 탈락 이유 |
|---|---|
| AWS 항목을 2단계 Terraform 뒤로 미룸 | ADR-003(MWAA 채택 여부)이 늦게 확정되고, 1단계 완료 기준에서 항목을 빼야 함 |
| 스파이크에 한해 콘솔 수동 생성 허용 | 규칙에 예외가 생기고, 무엇을 만들었는지 추적하기 어려움 |

## 근거
- 규칙을 지키면서 1단계 완료 기준(§7 전 항목, `bench/CACHES.md`)을 유지한다.
- 스파이크에서 만든 코드 일부(Athena workgroup 스캔 상한, EC2 정의)는 2단계에서 다시 쓴다.
