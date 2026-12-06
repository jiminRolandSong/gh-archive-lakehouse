# ADR-027: Snowflake 제거 (3단계 7번)

한국어 · [English](027-remove-snowflake.en.md)

- 상태: 승인 (2026-11-29)
- 관련: ADR-008·015 (Snowflake는 기준값 측정까지만), ADR-019 (새 저장소), ADR-020 (v1 Lambda를 가져오지 않음), ADR-024\~026
- 절차: `docs/runbooks/remove-snowflake.md`

## 배경
Snowflake 기준값(Q1\~Q4)은 2026-11-28에 측정을 마쳤다 (PR #6, `bench/results/snowflake_native_M_20261128T063423Z.jsonl`).
수집·변환·인사이트·대시보드가 모두 S3 + Iceberg + Athena로 옮겨져(PR #7\~#13) 파이프라인에서 Snowflake를 읽거나 쓰는 곳이 없다.

## 결정
1. **Snowflake 쪽은 GH Archive 관련 객체를 모두 지운다.** `GH_ARCHIVE` 데이터베이스(RAW, dbt_jimin_dev, BENCH 스키마), `BENCH_WH`·`COMPUTE_WH`,
   `TRANSFORMER` 역할, v1 S3 연동, 측정용 키 쌍. 계정과 로그인 사용자는 남긴다.
2. **AWS의 v1 자원을 지운다.** v1 Lambda `gh-archive-ingestion`(환경 변수에 Snowflake 비밀번호) + 로그 그룹, ECR `gh-archive-ingestion`,
   v1 Lambda 역할, 콘솔이 만든 v1 일정 역할, `gh-archive-snowflake-role`(Snowflake 계정을 신뢰하고 `AmazonS3FullAccess`를 가진 역할),
   지난 시험 워크플로 로그 그룹 3개. Terraform 밖에서 만든 것이라 CLI로 지운다.
3. **저장소에서 `airflow/`를 지운다.** v1 DAG 2개는 v1 Lambda와 Snowflake를 불러 동작하지 않는다. 매일 작업은 MWAA Serverless가 한다.
   v1 저장소에 원본이 남아 있다. ADR-019의 "로컬 개발·백필용으로 남긴다"를 바꾼다: 백필은 노트북에서 dbt를 직접 돌린다.
4. **기준값 측정 코드와 결과는 남긴다.** `bench/engines/snowflake_native.py`, `bench/config/snowflake_native.toml`, `bench/layouts/snowflake_native/`,
   `bench/queries/v1/snowflake/`, `bench/results/snowflake_native_*`, `tests/test_snowflake_native.py`.
   - 결과의 출처이고, 4단계 다른 엔진 SQL이 따라야 할 쿼리 로직과 결과 해시 정규화(`result_fingerprint`)가 여기에 있다.
   - 다시 실행할 수는 없다 (파일 머리에 표시). snowflake-connector는 어떤 requirements에도 없고, 측정 때 따로 설치했다.
5. **v1 Streamlit 앱은 지운다.** Snowflake가 없으면 오류 화면만 남는다. v1 기록은 v1 저장소(코드·README·스크린샷)가 맡는다.

## 감수하는 것
- Snowflake 기준값은 다시 잴 수 없다. 측정 조건(X-Small, 결과 캐시 끔, 콜드/웜 정의)은 결과 파일 메타데이터와 PR #6·ADR-021에 남아 있다.
- 데이터베이스는 보존 기간(기본 1일) 안에서만 `undrop`으로 되돌릴 수 있다.
