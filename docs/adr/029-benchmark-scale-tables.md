# ADR-029: 규모별 벤치마크 고정 테이블, 실행기 파일 이름, Q5~Q7 형태

한국어 · [English](029-benchmark-scale-tables.en.md)

- 상태: 승인 (2026-11-29)
- 관련: ADR-009·016 (규모와 고정 기간), ADR-010 (측정), ADR-011·017 (데이터 위치), ADR-013 (레이아웃 실험), ADR-014·021 (쿼리 세트 v1), ADR-024 (매일 작업 VACUUM)

## 배경
- silver(`gh_archive_silver.silver_events`)에는 7월 전체가 있고 11월부터 매일 하루씩 더해진다. "M = 07-20~26"을 쿼리마다 어떻게 적용할지 정한 문서가 없었다.
- 매일 작업이 silver에 쓸 때마다 스냅샷 ID가 바뀌고, 7일 VACUUM 때문에 지난 스냅샷으로 다시 잴 수 없다. 결과 행의 스냅샷 ID(CLAUDE.md §5-3)가 재현성 증거가 되려면 바뀌지 않는 테이블이 필요하다.
- 5단계 E1(파티션 있음/없음)·E2(작은 파일)는 "같은 쿼리, 다른 테이블"이다. SQL 파일을 테이블마다 복사하지 않으면서, SQL 문자열을 조합하지 않아야 한다 (CLAUDE.md §4).

## 결정 1: 규모마다 고정 테이블을 따로 만든다

- Athena CTAS로 silver에서 규모 구간만 복사한 Iceberg 테이블을 만든다. 칸·파티션·압축은 silver와 같다 (`day(created_at)`, 정렬 없음, Parquet zstd). 날짜 파티션마다 데이터 파일 1개가 되게 맞춘다 (매일 작업의 silver와 같은 배치, ADR-024).
- 쿼리는 날짜 조건 없이 테이블 전체를 읽는다. Snowflake 기준값도 M만 담은 테이블 전체를 읽었다 (ADR-021). 그래서 M 결과 해시를 그대로 비교할 수 있다.
- 이 레이아웃의 ID는 `silver_day`다. 만드는 SQL과 기록은 `bench/layouts/silver_day/`.
- 1차는 XS(노트북 개발용)·S·M. L은 2차 (ADR-015).
- **만든 뒤에는 바꾸지 않는다** (INSERT·DELETE·OPTIMIZE·VACUUM 없음). 다시 만들면 스냅샷 ID가 바뀌므로, 새 기록을 추가하고 이전 결과와 섞어 비교하지 않는다.
- DuckDB 로컬 사본과 PostgreSQL 적재도 이 테이블의 파일에서 가져간다. 세 엔진이 같은 파일을 읽는다.

## 결정 2: 레이아웃 × 규모마다 Glue 데이터베이스, 테이블 이름은 고정

- 데이터베이스 이름 `gh_archive_bench_<레이아웃>_<규모>` (예: `gh_archive_bench_silver_day_m`). 안의 테이블은 항상 `silver_events`, `silver_pr_labels`.
- 벤치마크 SQL은 데이터베이스 없이 테이블 이름만 쓴다. 실행기가 엔진마다 읽을 곳을 고른다:
  - Athena: `StartQueryExecution`의 `QueryExecutionContext.Database`
  - DuckDB: 로컬 사본의 Iceberg 메타데이터를 가리키는 뷰 `silver_events`, `silver_pr_labels`
  - PostgreSQL: 규모·레이아웃별 스키마에 적재하고 `search_path`로 고른다
  - Snowflake 기준값이 세션 스키마(`GH_ARCHIVE.BENCH`)로 한 것과 같은 방식이다.
- 데이터베이스는 Terraform이 만든다 (`infra/terraform/main/catalog.tf`의 `aws_glue_catalog_database.bench`). 매일 작업용 `layer`와 다른 리소스로 둬서 매일 작업 역할에 권한이 가지 않고, 매일 VACUUM 대상(`INCREMENTAL_TABLES`)도 아니다. 테이블은 사람이 CTAS로 만든다 (dbt가 테이블을 만드는 것과 같은 취급).
- 데이터 위치: `s3://<lake 버킷>/bench/<레이아웃>_<규모>/<테이블>/`.
- 5단계 변형 테이블은 `bench_layouts`에 레이아웃을 추가하고 `bench/layouts/<레이아웃>/`에 만드는 SQL을 둔다.

검토한 다른 안
- 쿼리마다 날짜 조건: 날짜 조건이 파티션 건너뛰기(E1 효과)를 모든 쿼리에 섞고, "파티션 없음" 변형은 7월·11월 전체를 읽는다. 스냅샷도 매일 바뀐다.
- 데이터베이스 하나 + 실행기가 SQL의 테이블 이름을 바꿔 넣기: SQL 문자열 조합 금지 규칙의 예외가 필요하다.
- 데이터베이스 하나 + 테이블마다 SQL 파일 복사: 파일 수가 엔진 × 규모 × 레이아웃만큼 늘고 복사본끼리 어긋날 위험이 있다.

## 결정 3: 실행기 파일 이름은 `<엔진>_engine.py`

- `duckdb_engine.py`, `athena_engine.py`, `postgres_engine.py`. `bench/engines/duckdb.py`를 스크립트로 실행하면 그 폴더가 import 경로 맨 앞에 들어가 `import duckdb`가 라이브러리 대신 자기 자신을 불러온다. 세 엔진의 이름 규칙을 같게 둔다.
- `snowflake_native.py`는 보관용이라 그대로 둔다 (ADR-027).

## 결정 4: Q5·Q6·Q7의 형태와 값

결과 칸은 정수·날짜·문자열만, ORDER BY 없음 (ADR-021). 정확한 SQL은 4단계 DuckDB PR에서 쓰고 v1 동결 때 확정한다.

| 쿼리 | 실험 | 형태 |
|---|---|---|
| Q5 특정 하루 | E1 | `created_at`이 **2026-07-22**인 행만 골라 이벤트 종류별 집계. 07-22는 XS~L 모든 규모에 들어 있다. S 테이블은 07-22 하루뿐이라 S에서는 건너뛸 파티션이 없다 (차이 없음이 기준선, 차이는 M에서 본다) |
| Q6 특정 저장소 | E3 | `repo_id` 하나로 골라 날짜·이벤트 종류별 집계. 저장소 = **XS 구간(07-22 14시)에 이벤트가 가장 많은 repo_id** (같으면 작은 repo_id). 모든 규모에서 결과가 나온다. 실제 값은 DuckDB PR에서 XS 테이블로 찾아 SQL 주석에 근거와 함께 고정한다 |
| Q7a `SELECT *` 쪽 | E4 | 7칸을 **모두 실제로 읽어야 답할 수 있는 집계**를 한 행으로 돌려준다 (예: 문자열 칸은 `sum(length(칸))`, 숫자 칸은 `sum(칸)`). 파일 통계(min/max, null 수)만으로 답할 수 있는 `count(*)`, `max()`는 쓰지 않는다 |
| Q7b 필요한 칸만 | E4 | Q7a와 같은 종류의 계산을 1~2칸으로만 한다 |

- Q7을 실제 `SELECT *`로 모든 행을 받는 형태로 하지 않는 이유: 수백만 행 전송 시간(Athena는 결과 파일 쓰기까지)이 섞여 저장 구조(컬럼 저장)가 아닌 전송을 재게 된다.
- 문자열 `max()`를 피하는 이유: PostgreSQL은 데이터베이스 정렬 규칙(collation)에 따라 문자열 비교 결과가 달라 엔진 간 해시가 어긋날 수 있다.
- Q7a·Q7b는 쿼리 세트 v1의 "Q7" 한 항목을 두 파일로 나눈 것이다 (ADR-014의 쿼리 수 7개는 그대로).
