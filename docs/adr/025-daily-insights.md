# ADR-025: 매일 인사이트 = Athena gold → Claude API → S3 JSON, 키는 SSM

한국어 · [English](025-daily-insights.en.md)

- 상태: 승인 (2026-11-29)
- 관련: ADR-016 (라벨 정의), ADR-021 (트렌딩 순위), ADR-023 (gold 90일), ADR-024 (매일 작업)
- 구현: phase 3 PR 7 (`insights/insights_generator.py`, `orchestration/mwaa/`, `infra/terraform/main/`)

## 배경
v1 인사이트는 Snowflake 마트 3개를 읽어 Claude API에 요약을 맡기고, 결과를 Snowflake 테이블 `mart_daily_insights`에 넣었다.
Streamlit 첫 탭이 그 테이블을 읽는다. 3단계에서 Snowflake를 없애므로 읽기·쓰기·키 보관을 모두 바꾼다 (기능은 그대로, ADR-019).

## 결정 1: 매일 작업의 세 번째 작업 `generate_insights`
- `dbt_build` 뒤에 `maintain_tables`와 나란히 돈다. gold만 읽고 VACUUM 대상(bronze·silver)은 읽지 않는다.
- 읽기: Athena `gh_archive_gold`의 마트 3개. 최신 데이터 날짜의 트렌딩 Top 10(순위 = `rolling_7d_contributors`),
  최근 7일 이벤트 분류별 추이, 최신 날짜의 라벨 Top 10(`labeled_pr_count`). 세 쿼리 합쳐 스캔 4KB.
- 프롬프트는 v1을 유지하고 바뀐 칸 이름과 "데이터에 없는 것은 추측하지 말 것"만 더했다.
  11월 원본에 PushEvent 등이 없어(issue #326) 비어 있는 분류를 모델이 지어내지 않게 하려는 것이다.
- 실패하면 작업이 실패하고 기존 실패 메일이 간다 (ADR-024). 데이터 적재는 이미 끝난 뒤라 영향이 없다.

## 결정 2: 저장 = S3 JSON (lake 버킷 `exports/insights/`)
- `exports/insights/date=YYYY-MM-DD/insight.json`과 `exports/insights/latest.json`. 날짜는 실행일이 아니라 마트의 최신 데이터 날짜.
- 내용: 날짜, 생성 시각, 모델, 토큰 사용량, 본문, 그리고 모델에 넘긴 데이터 전체 (나중에 "왜 이렇게 썼나"를 확인할 수 있게).
- 같은 날을 다시 돌리면 덮어쓴다 (멱등). 날짜별 파일이 기록이 된다.
- Streamlit은 6번에서 `latest.json`을 읽게 바꾼다 (gold도 파일로 내보내 읽는 B안과 같은 방식).

| 안 | 탈락 이유 |
|---|---|
| Iceberg 테이블 `gh_archive_gold.daily_insights` | 하루 1행을 위해 INSERT 쿼리와 테이블 관리가 필요하고, Streamlit이 읽으려면 결국 다시 파일로 내보내야 한다 |

## 결정 3: API 키 = SSM Parameter Store SecureString `/gh-archive/anthropic-api-key`
- 값은 사람이 CLI로 넣는다. Terraform에 넣지 않는다 (state에 키가 평문으로 남는다).
- 실행 역할에 그 파라미터 하나의 `ssm:GetParameter`와 SSM을 거친 `kms:Decrypt`(AWS 관리 키 aws/ssm)만 준다.
- 노트북에서 돌릴 때는 환경 변수 `ANTHROPIC_API_KEY`가 있으면 그것을 쓴다.

| 안 | 비교 |
|---|---|
| **SSM SecureString (선택)** | 무료. 버전 기록. 이 키는 사람이 바꿀 때만 바뀐다 |
| Secrets Manager | 비밀당 월 $0.40. 자동 교체·다른 계정 공유가 장점인데 API 키 하나에는 쓸 일이 없다 |
| 워크플로 환경 변수 | 값이 CloudFormation 템플릿과 Terraform state에 평문으로 남는다 |

## 결정 4: 모델 = `claude-sonnet-5-5`, anthropic 패키지 없이 HTTPS
- v1(Sonnet 4.6)의 최신판. Terraform 변수 `claude_model` → 워크플로 환경 변수 `CLAUDE_MODEL`이라 apply만으로 바꿀 수 있다.
- 비용: 입력 약 3천 토큰, 출력 약 500 토큰, 하루 1번 → 월 1달러 미만.
- Messages API를 `urllib`로 직접 부른다. anthropic 패키지는 워커에 사전 설치되어 있지 않고, 넣으면 httpx 등 의존성이
  사전 설치본(pydantic 등)과 겹칠 수 있다. 호출 하나라 패키지 없이도 짧다.

## 감수하는 것
- 인사이트는 항상 "가장 최근 데이터 날짜"를 요약한다. 손으로 옛 날짜를 다시 돌려도 인사이트는 최신 날짜다.
- `latest.json`은 마지막 실행이 덮어쓴다. 옛 날짜 데이터로 gold가 바뀌는 일은 없으므로(ADR-023, 데이터 날짜 기준) 문제 되지 않는다.
- v1 Airflow DAG(`airflow/dags/gh_archive_daily_insights.py`)와 Streamlit의 "지금 생성" 버튼은 옛 함수를 부르므로 깨진다.
  둘 다 이미 Snowflake 연결 때문에 동작하지 않으며 6번(Streamlit)·7번(Snowflake 제거)에서 정리한다.
