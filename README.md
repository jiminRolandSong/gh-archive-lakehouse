# GH Archive Lakehouse Benchmark

같은 GH Archive 데이터와 같은 쿼리를, **Iceberg 테이블의 저장 방식과 쿼리 엔진만 바꿔 가며** 측정하고, 성능·비용 차이가 왜 나는지 저장 구조로 설명하는 프로젝트입니다.

- 측정하는 숫자: 실행 시간, 읽은 데이터 양, 쿼리당 비용
- 레이아웃 실험 (엔진 고정): 파티션, 작은 파일 vs 컴팩션, 정렬, 컬럼 선택, JSON vs 타입 컬럼
- 엔진 비교 (테이블 고정): DuckDB, Athena, PostgreSQL(힙 / 인덱스), Snowflake 기준값

> **상태: 3단계 (파이프라인 이전) 진행 중.** 매일 파이프라인(S3 + Iceberg + Athena + dbt, MWAA Serverless)은 돌고 있고, 벤치마크 결과 숫자는 아직 없습니다.

## 이전 버전

v1(Snowflake 파이프라인 + Streamlit 대시보드)은 [`gh-archive-dbt`](https://github.com/jiminRolandSong/gh-archive-dbt)에 그대로 있습니다. 이 저장소는 v1에서 필요한 파일만 가져와 새로 시작했습니다 ([ADR-019](docs/adr/019-new-repository.md)).

## 대시보드 (Streamlit)

`streamlit_app.py`는 매일 작업이 S3 `exports/`에 내보낸 JSON만 읽습니다 ([ADR-026](docs/adr/026-streamlit-reads-exports.md)).

Streamlit Community Cloud 배포 (처음 한 번):
1. 읽기 전용 키 만들기: `aws iam create-access-key --user-name gh-archive-streamlit` (Terraform `streamlit.tf`가 사용자를 만든다)
2. share.streamlit.io → Create app → 이 저장소, 브랜치 `main`, 파일 `streamlit_app.py`
3. Advanced settings → Secrets:
   ```toml
   [aws]
   access_key_id = "..."
   secret_access_key = "..."
   bucket = "gh-archive-lake-<계정 ID>"
   ```

노트북에서: `$env:LAKE_BUCKET = terraform "-chdir=infra/terraform/main" output -raw lake_bucket` 후 `streamlit run streamlit_app.py` (AWS CLI 기본 자격 증명 사용).

## 문서

- 전체 설계: [`docs/phase0-design.md`](docs/phase0-design.md)
- 결정 기록: [`docs/adr/`](docs/adr/)
- 1단계 스파이크 결과: [`docs/spike/phase1-results.md`](docs/spike/phase1-results.md)
- 코딩 에이전트 규칙: [`CLAUDE.md`](CLAUDE.md)
