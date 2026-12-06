# ADR-019: 업그레이드는 새 저장소 `gh-archive-lakehouse`에서 한다

한국어 · [English](019-new-repository.en.md)

- 상태: 승인 (2026-11-22)
- 관련: 설계 §3 "현재 구조에서 바뀌는 부분", ADR-008·015 (Snowflake 제거와 기준값)

## 결정
- 레이크하우스·벤치마크 작업은 새 저장소 **`gh-archive-lakehouse`**에서 한다.
- 기존 저장소 **`gh-archive-dbt`는 v1(Snowflake 파이프라인)으로 그대로 둔다.** 덮어쓰지 않는다.
- 새 저장소는 **필요한 파일만 가져와 새로 시작**한다. 기존 커밋 이력은 가져오지 않는다.
  - 첫 커밋은 v1에서 가져온 파일을 **수정 없이** 그대로 담고, 커밋 메시지에 v1 커밋 SHA를 적는다. 이후 변경이 diff로 보이게 하기 위해서다.

## 가져오는 것 / 가져오지 않는 것 (v1 커밋 `f60c448` 기준)

| 가져옴 (수정 없이) | 이유 |
|---|---|
| `ingestion/lambda_function.py`, `Dockerfile`, `requirements.txt`, `backfill.py` | 3단계에서 Snowflake 부분을 지우고 새 Lambda로 Terraform 배포한다 (2단계 import는 하지 않음, ADR-020) |
| `models/`, `macros/`, `dbt_project.yml`, `packages.yml`, `package-lock.yml`, `profiles.yml.template` | 3단계에서 dbt-athena로 고쳐 쓴다. 원본이 있어야 변환 diff를 리뷰할 수 있다 |
| `airflow/` | 로컬 개발·백필용으로 남긴다 (ADR-003). **2026-11-29 삭제** (매일 작업은 MWAA Serverless, ADR-027) |
| `streamlit_app.py`, `insights/` | 데이터 소스 연결만 바꾼다 (기능 추가 없음) |
| `requirements.txt`, `.gitignore` | 기준 의존성. 3단계에서 Snowflake 의존성을 지운다 |

| 가져오지 않음 | 이유 |
|---|---|
| `analyses/snowlake_setup/` | 제거 대상 Snowflake 실험 코드 (ADR-008) |
| `docs/screenshots/`, `docs/lineage_graph.png`, v1 README | v1 결과물. v1 저장소에 남긴다. 새 README는 v1 링크만 건다 |
| 빈 폴더용 `.gitkeep` (`analyses/`, `seeds/`, `snapshots/`, `tests/`, `docs/`) | 필요할 때 만든다 |

## 근거
- v1이 그대로 남아 "옮기기 전(Snowflake)과 후(Iceberg)"를 저장소 단위로 보여 줄 수 있다.
- 새 저장소의 이력이 처음부터 이 프로젝트의 결정과 변경만 담는다. 리뷰어가 따라가기 쉽다.

## 주의할 점
- **AWS 리소스는 두 저장소가 공유한다.** 운영 중인 Lambda, EventBridge 규칙, raw S3 버킷은 하나다.
  - 3단계에서 새 저장소의 Lambda(S3 업로드만)를 배포하면 v1의 Snowflake 적재가 멈춘다. **Snowflake 기준값(Q1~Q4)을 먼저 측정한 뒤에** 배포한다 (ADR-015, 설계 §6 3단계 순서 그대로).
  - 그 시점에 v1 README에 "이 날짜 이후 보관(archived)"을 적고, GitHub에서 보관 처리를 검토한다.
- 1단계 스파이크 중 v1 저장소의 로컬 브랜치(`phase1-spike`)에 만든 스크립트와 문서는 새 저장소로 옮기고, v1에는 남기지 않는다.
