# ADR-026: Streamlit은 매일 작업이 S3에 내보낸 JSON만 읽는다 (B안)

한국어 · [English](026-streamlit-reads-exports.en.md)

- 상태: 승인 (2026-11-29)
- 관련: ADR-019 (Streamlit은 데이터 소스만 바꾼다), ADR-024 (매일 작업), ADR-025 (인사이트 JSON)
- 구현: phase 3 PR 8 (`streamlit_app.py`, `orchestration/mwaa/pipeline.py`, `infra/terraform/main/streamlit.tf`)

## 배경
v1 Streamlit은 Snowflake 마트를 쿼리했다. 3단계에서 Snowflake를 없애므로 gold(Athena, Iceberg)를 읽게 바꿔야 한다.
앱은 Streamlit Community Cloud에서 돈다. 여기서는 AWS 역할을 빌릴 수 없어(OIDC 불가) 어떤 방식이든 장기 키가 필요하다.

## 결정 1: 매일 작업의 네 번째 작업 `export_gold`가 gold를 JSON으로 내보낸다
- `dbt_build` 뒤에 나란히 돈다. 화면이 쓰는 범위만 내보낸다:
  트렌딩 Top 20(gold 90일 전체), 이벤트 분류 추이 최근 30일, 라벨 Top 20(gold 90일 전체). 동점 때문에 날짜당 20행을 넘을 수 있다.
- `s3://<lake>/exports/gold/{trending_repos,activity_trends,label_usage}.json` + `manifest.json`(내보낸 시각, 데이터 날짜, 행 수).
  데이터 파일을 먼저 쓰고 manifest를 마지막에 쓴다. 매번 덮어쓴다 (멱등).
- Athena 결과는 문자열이라 숫자 칸만 숫자로 바꾼다. 칸 이름으로 정한다 (라벨 이름 `2024` 같은 값이 숫자로 바뀌지 않게).
- 비용: 세 쿼리 합쳐 스캔 4KB, 파일 합쳐 수백 KB.

## 결정 2: 읽기 전용 IAM 사용자 `gh-archive-streamlit`
- 권한은 lake 버킷 `exports/*`의 `s3:GetObject` 하나. 목록 보기도 없다.
- 키가 새어도 볼 수 있는 것은 어차피 대시보드에 공개되는 집계와 인사이트 글뿐이다.
- 접근 키는 사람이 CLI로 만들어 Streamlit Secrets에 넣는다. Terraform으로 만들지 않는다 (state에 비밀 키가 남는다).

| 안 | 탈락 이유 |
|---|---|
| A안: Streamlit이 Athena 직접 조회 | Athena·Glue·S3(결과 쓰기) 권한이 있는 넓은 키가 필요하고, 방문마다 쿼리 비용과 몇 초의 대기가 생긴다 |
| 공개 버킷 | 키는 없지만 버킷 주소(계정 ID 포함)가 드러나고, 누구나 내려받아 전송 비용이 생길 수 있다 |

## 결정 3: 화면은 그대로, 바뀐 칸만 따라간다 (ADR-019)
- 트렌딩: 순위 기준과 막대 그래프가 `rolling_7d_contributors`(ADR-021). 표에 이 칸을 추가했다.
- 라벨: `label_applied_count` → `labeled_pr_count`(ADR-016).
- 인사이트: `exports/insights/latest.json`. "Data date"를 함께 보여 준다.
- 사이드바 "마지막 갱신": `manifest.json`의 데이터 날짜와 내보낸 시각. v1은 staging 테이블의 최대 시각이었다.
- 파이프라인 탭: 새 구조(EventBridge → Lambda → S3 raw → MWAA Serverless dbt-athena → bronze/silver/gold → Claude → exports → Streamlit)로 바꿨다. v1 버킷 이름(계정 ID)을 지웠다.
- **"Generate New Insight" 버튼은 없앴다.** 파일만 읽는 앱에 Athena 권한과 Claude 키를 줘야 하고, 누구나 눌러 비용을 쓸 수 있다. 인사이트는 매일 03:30 UTC에 자동으로 만든다.
- 캐시 10분 (v1 5분). 파일이 하루 한 번 바뀐다.

## 배포
- 새 Community Cloud 앱을 이 저장소 main의 `streamlit_app.py`에 연결한다. 의존성은 루트 `requirements.txt`(Snowflake·anthropic 제거, boto3 추가).
- v1 앱(`gh-archive-dbt-jimin.streamlit.app`)은 v1 저장소에 연결된 채 둔다 (v1 저장소 수정 금지). 7번에서 처리를 정한다.

## 감수하는 것
- 화면 데이터는 하루 한 번 바뀐다 (v1도 마트가 하루 단위였다).
- 장기 키 하나를 관리한다. 새면 `aws iam delete-access-key` 후 새로 만들어 Secrets만 바꾼다.
