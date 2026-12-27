# ADR-036: Grafana Cloud에서 파이프라인 상태와 gold 마트를 본다

한국어 · [English](036-grafana-dashboards.en.md)

- 상태: 제안 (2026-12-27, 이 PR을 머지하면 승인)
- 관련: ADR-024 (매일 작업, CloudWatch 대시보드와 알람), ADR-026 (Streamlit은 내보낸 JSON만 읽는다)
- 구현: `infra/terraform/main/grafana.tf`, `grafana/dashboards/`

## 배경
파이프라인 상태는 AWS 콘솔의 CloudWatch 대시보드에서만 볼 수 있다. 소유자가 다른 프로젝트에서 이미 Grafana Cloud를 쓰고 있어서, 이 프로젝트의 상태와 데이터도 같은 곳에서 보기로 했다.

## 결정
1. **대시보드 두 개를 둔다.** `GH Archive Pipeline`(CloudWatch 지표와 로그)과 `GH Archive Activity`(gold 마트, Athena).
2. **접근 키 없이 역할을 빌려준다.** Grafana의 AWS 계정이 `gh-archive-grafana` 역할을 빌린다(Grafana Assume Role). 신뢰 정책의 외부 ID 조건으로 이 Grafana 스택만 허용한다. 외부 ID는 비밀값이 아니다.
3. **읽을 수 있는 범위를 좁힌다.** 로그는 수집 Lambda와 매일 작업 그룹 두 개, 테이블은 gold만이다. raw, bronze, silver, 벤치마크 테이블은 읽지 못한다. 쓰기는 쿼리 결과 위치(`athena-results/grafana/`)에만 한다.
4. **Athena workgroup을 따로 둔다.** `gh-archive-grafana`는 쿼리당 스캔 상한이 100MB다. 매일 작업의 스캔량 지표와 섞이지 않는다.
5. **자동 새로고침은 끄고, 같은 쿼리 결과는 60분 동안 다시 쓴다.** 데이터가 하루 한 번 바뀌기 때문이다. 결과 재사용은 대시보드에만 해당하고, 벤치마크의 "결과 캐시 금지"는 그대로다.
6. **알림은 지금처럼 CloudWatch 알람과 SNS 메일이 맡는다.** Grafana에 같은 알림을 또 만들지 않는다.
7. **대시보드 정의는 저장소의 JSON이 원본이다.** 화면에서 고치면 JSON으로 내보내 커밋한다. Streamlit은 바꾸지 않는다.
8. **두 대시보드를 공개 링크로도 연다 (2026-12-27 추가).** README에서 로그인 없이 볼 수 있게 한다. 방문자는 저장된 쿼리만 실행한다. 기간은 Pipeline에서만 바꿀 수 있고 Activity에서는 바꿀 수 없다. 공개 링크는 변수를 지원하지 않아서 NAT 인스턴스 ID를 쿼리에 직접 적는다. 버킷 이름(계정 ID 포함)은 응답에 나오지 않게 합계 식으로 읽는다.

| 안 | 탈락 이유 |
|---|---|
| IAM 사용자의 접근 키를 Grafana에 저장 | 관리하고 교체해야 할 장기 키가 하나 더 생긴다 |
| 기존 workgroup `gh-archive` 함께 쓰기 | 쿼리당 상한이 10GB라 실수한 쿼리의 비용이 크고, 스캔량 지표가 섞인다 |
| 대시보드를 Terraform Grafana provider로 관리 | provider와 Grafana 토큰(비밀값)이 CI와 state에 추가된다. 대시보드 두 개에는 과하다 |

## 비용
- Athena: 쿼리 하나의 스캔은 수십 KB 이하라서 최소 과금 10MB(약 $0.00005)가 적용된다. 활동 대시보드를 한 번 열면 쿼리 6개, 약 $0.0003이다.
- CloudWatch: 지표 API는 1,000개당 $0.01, Logs Insights는 스캔 GB당 $0.005이다. 로그가 1MB 안팎이라 한 번 열 때 $0.001이 안 된다.

## 감수하는 것
- Grafana Labs의 AWS 계정을 신뢰한다. 끊으려면 `gh-archive-grafana` 역할을 지우면 된다.
- 공개 링크는 방문할 때마다 쿼리를 실행한다. 같은 Athena 쿼리는 60분 동안 결과를 다시 쓰지만, 방문이 몰려 비용이 늘면 Grafana에서 공유를 멈춘다.
- NAT 인스턴스를 다시 만들면 대시보드의 인스턴스 ID도 고쳐야 한다.
- 저장소의 JSON과 Grafana 화면이 자동으로 맞춰지지 않는다.
