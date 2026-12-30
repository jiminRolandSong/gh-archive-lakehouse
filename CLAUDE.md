# CLAUDE.md: GH Archive Lakehouse Benchmark

한국어 · [English](CLAUDE.en.md)

> 이 저장소에서 작업하는 코딩 에이전트를 위한 규칙이다.
> 설계 전체: `docs/phase0-design.md` / 결정 근거: `docs/adr/`
> 설계 문서나 ADR과 충돌하는 작업을 요청받으면, 진행하지 말고 충돌 지점을 사람에게 알린다.
> 이 저장소(`gh-archive-lakehouse`)는 v1 저장소 `gh-archive-dbt`(Snowflake 파이프라인)에서 필요한 파일만 가져와 새로 시작했다 (ADR-019). v1은 수정하지 않는다.

## 1. 프로젝트 목적

GH Archive 이벤트를 S3 위 Apache Iceberg 테이블로 저장하고, **같은 데이터와 같은 쿼리**를 테이블 저장 방식과 쿼리 엔진만 바꿔 가며 측정해서 **성능·비용 차이의 원인을 저장 구조 관점에서 설명**한다.

- 주인공은 벤치마크와 원인 분석이다. 파이프라인(dbt, 오케스트레이션, Streamlit)은 데이터를 만드는 수단이다.
- 모든 PR은 저장소 소유자가 리뷰하고, 리뷰어가 **코드를 한 줄씩 설명할 수 있어야** 한다. 영리한 코드보다 읽기 쉬운 코드를 쓴다.

## 2. 아키텍처

```
GH Archive ─(EventBridge 매시)→ Lambda ─→ S3 raw/year=/month=/day=/hour=/
                                              │ Athena 외부 테이블
                                              ▼
                       bronze_events (Iceberg, payload = JSON 문자열)
                                              │ dbt-athena
                                              ▼
           silver_events (day 파티션)   silver_pr_labels (라벨 1개 = 1행)
                                              │ dbt-athena
                                              ▼
                       gold: 기존 마트 4개 + daily_insights → Streamlit
카탈로그: AWS Glue
오케스트레이션: MWAA Serverless (ADR-003, 사설 VPC + NAT 인스턴스. dbt는 하위 프로세스로 실행) — 매일 1회: dbt build → (VACUUM · gold 내보내기 · 인사이트 나란히)
벤치마크 엔진: DuckDB(EC2 로컬 사본) · Athena(S3) · PostgreSQL(EC2, 힙 / 인덱스 두 버전)
측정 환경: 개발은 노트북(XS·S), 정식 측정은 EC2 m7i.xlarge (측정할 때만 생성, ADR-017)
기준값: Snowflake 네이티브 테이블 Q1~Q4 (제거 전 1회만)
```

**확정된 설계 (바꾸려면 새 ADR 필요)**
- 쓰기 엔진 Athena, 카탈로그 Glue (ADR-001)
- Lambda는 S3 업로드만 한다. Snowflake 코드는 남기지 않는다 (ADR-002, 008)
- silver 컬럼은 벤치마크 쿼리가 쓰는 것만. event_id는 string (ADR-006)
- 파티션 `day(created_at)`, 정렬 없음, 컴팩션 없음(하루를 한 번에 써서 파티션당 파일 1개), 스냅샷 7일 (ADR-006, 007, 024)
- dbt 증분 = 날짜 범위(`start_day`·`end_day`, 기본 어제)를 pre_hook DELETE 후 append. 다음 날 0\~2시 파일까지 읽고 created_at으로 거른다. bronze·silver는 `full_refresh=false`. silver_pr_labels도 day 파티션 (ADR-022)
- gold 마트는 가장 최근 데이터 날짜를 포함한 90일(`gold_window_days`)만 매일 다시 계산한다. v1 마트 로직을 Athena 문법으로 옮겼다 (ADR-023)
- 매일 작업 = MWAA Serverless `gh-archive-daily` 03:30 UTC: `dbt_build`(실행 예정일의 전날, 날짜를 dbt에 직접 넘김) → `maintain_tables`(VACUUM 7일). OPTIMIZE 없음(파티션당 파일 1개). 워크플로는 Terraform이 CloudFormation 스택으로, 코드 zip은 사람이 `build_bundle.py`로 빌드·업로드. 실패 이벤트·26시간 성공 없음 → SNS 메일, 대시보드 `gh-archive` (ADR-024)
- 매일 인사이트 = `generate_insights`(dbt_build 뒤, maintain_tables와 나란히): gold 마트 3개 → Claude API(`claude-sonnet-5-5`, urllib) → `s3://<lake>/exports/insights/latest.json`·날짜별 파일. API 키는 SSM SecureString `/gh-archive/anthropic-api-key` (사람이 CLI로, Terraform 밖) (ADR-025)
- Streamlit = 매일 작업 `export_gold`가 쓴 `exports/gold/*.json`과 인사이트(`latest.json`, 지난 날짜는 날짜별 파일, 12-05부터, ADR-037)만 읽음. 읽기 전용 IAM 사용자 `gh-archive-streamlit`(exports/* GetObject만, 키는 CLI로 만들어 Streamlit Secrets에). 생성 버튼 없음, Community Cloud 새 앱 (ADR-026). 예외로 Benchmark 탭은 저장소의 `bench/report/output/second_round/dashboard.json`을 읽는다 (ADR-035)
- Grafana Cloud 대시보드 2개: `GH Archive Pipeline`(CloudWatch), `GH Archive Activity`(gold 마트, Athena). 접근 키 없이 읽기 전용 역할 `gh-archive-grafana`를 빌려준다. 전용 workgroup `gh-archive-grafana`(쿼리당 100MB), 자동 새로고침 없음, 알림은 CloudWatch·SNS 그대로 (ADR-036)
- dbt는 하루 1회 실행한다 (ADR-015)
- Trino는 사용하지 않는다. Snowflake는 **제거 전 기준값 측정(Q1\~Q4) 용도로만** 쓰고, 그 뒤 파이프라인에서 완전히 제거한다 (ADR-008, 015)
- Snowflake는 2026-11-29에 제거했다 (DB·웨어하우스·역할·S3 연동, v1 Lambda·ECR·역할, `airflow/`). 기준값 측정 코드·결과(`bench/*snowflake*`)만 보관용으로 남는다. 다시 실행할 수 없다 (ADR-027)
- 범위는 1차 / 2차 완성선으로 나뉜다. 2차 작업은 1차 완료 전에 시작하지 않는다 (ADR-015)
- 고정 기간은 **2026년 7월**: XS = 07-22 14시, S = 07-22, M = 07-20\~26, L = 07-01\~30 (ADR-016)
- PostgreSQL은 서버 크기 기준 설정 한 벌로 측정한다 (`shared_buffers` 4GB, `work_mem` 256MB 등, 쿼리별 조정 없음, 실제 값을 결과에 기록). 재현성 임계값은 로컬 엔진 5% / Athena 15%, 짧은 쿼리는 차이 0.05초 / 0.5초 이하면 통과 (ADR-028). PG 주 결과는 ADR-028 설정, 6단계에서 기본값도 Q1\~Q3 × 힙·인덱스로 함께 잰다 (ADR-030)
- 벤치마크는 규모별 고정 테이블을 읽는다: Glue DB `gh_archive_bench_<레이아웃>_<규모>` 안의 `silver_events`·`silver_pr_labels` (silver에서 CTAS로 복사, 만든 뒤 변경 금지). SQL은 테이블 이름만 쓰고 실행기가 DB(Athena)·뷰(DuckDB)·스키마(PG)를 고른다. 실행기 파일은 `<엔진>_engine.py` (ADR-029)
- 5단계 변형 테이블(ADR-031): `silver_nopart`(E1, 파티션 없음)·`silver_hourly`(E2, 1시간씩 INSERT)는 `silver_day`에서, `bronze_day`(E5)는 운영 bronze에서 만든다. 실험이 읽는 테이블만 담는다. E5 bronze 쿼리는 `bench/queries/e5/duckdb/q4_label_usage.sql`(동결, 쿼리 이름은 v1과 같고 silver Q4와 해시가 같아야 유효). 레이아웃별 테이블·쿼리 세트·쿼리는 `bench/engines/common.py`의 `LAYOUTS`. DuckDB 읽은 파일 수·바이트는 측정과 따로 1회 기록
- 2차 측정(ADR-033): 측정 전에 `bench/preregistration/<세션 날짜>.md`(잴 칸, 판정 규칙, 예상 방향)를 PR로 머지한다. 3회차 = 1회차 예열(판정·표에 안 씀), 2·3회차로 재현성 판정과 방향 확정, 표는 3회차. 임계값은 ADR-028 그대로. E2에 `silver_day_rg24`(하루 파일 1개, 행 그룹 약 24개) 추가. E3 정렬 테이블 `silver_day_sorted`는 같은 설정의 `silver_day_rg24`와 Q6으로 비교한다. L은 DuckDB 파일은 메모리 안, PG 힙은 안 들어갈 수 있음을 조건으로 적는다. PG L은 Q1·Q5·Q6만, 쿼리당 10분 제한 (넘으면 "10분 초과")
- Q4는 라벨별 "라벨이 붙은 PR 수"(`count(distinct repo_id, pr_number)`) 일별 Top 20 (ADR-016)
- Q1 순위는 7일 이동 고유 기여자 합(`rolling_7d_contributors`). Q2는 첫 활동 날 코호트, Q3는 전날 비교 (벤치마크 쿼리만, gold 마트는 월 코호트·7일 전 비교 그대로). 벤치마크 쿼리 결과는 정수·날짜·문자열 칸만, ORDER BY 없음 (ADR-021)
- 개발·기능 확인은 노트북(XS·S), `bench/results/`에 남기는 정식 측정은 EC2 m7i.xlarge On-Demand(us-east-1)에서만 한다 (ADR-017)
- 1단계 AWS 스파이크는 `infra/terraform/spike/` 임시 Terraform으로 하고 끝나면 destroy (ADR-018). 2단계에서 EC2 부분을 `main/`으로 옮기고 삭제함
- Terraform state는 S3 + 네이티브 잠금, 버킷은 `infra/terraform/bootstrap/`. 기존 Lambda는 import하지 않는다(비밀값이 state에 남음). 리전 us-east-1 (ADR-020)
- 작업 저장소는 `gh-archive-lakehouse`. v1 `gh-archive-dbt`는 건드리지 않는다. AWS 리소스(Lambda, EventBridge, raw 버킷)는 두 저장소가 공유하므로, 새 Lambda 배포는 Snowflake 기준값 측정 뒤에 한다 (ADR-019)
- PR 라벨은 `payload.labels`(PR의 현재 라벨 전체)를 펼친다. `payload.pull_request`에는 id, url, number, head, base만 있다 (2025-10 GitHub Events API 변경, ADR-016)

## 3. 디렉터리 구조

```
ingestion/         Lambda 수집 코드 (S3 업로드만), backfill.py, check_hour_sizes.py, download_hours.py
models/            dbt 모델 (bronze, silver, gold)
macros/            dbt 매크로
orchestration/     MWAA Serverless 매일 작업: YAML 정의, pipeline.py, 코드 zip 빌드 (ADR-003, 024)
streamlit_app.py   대시보드. S3 exports/ JSON만 읽음 (ADR-026, 기능 추가 금지)
streamlit_benchmark.py  Benchmark 탭. 저장소의 dashboard.json만 읽음 (ADR-035). 이름표와 설명 글은 streamlit_benchmark_text.py
grafana/dashboards/  Grafana Cloud 대시보드 JSON (원본). 화면에서 고치면 내보내 커밋한다 (ADR-036)
insights/          Claude 인사이트 생성 (기존 유지)
bench/
  queries/v1/      동결된 벤치마크 SQL 7개(Q7은 q7a·q7b). 엔진별 방언은 queries/v1/<engine>/. 파일 해시는 FROZEN.json (tests/test_queries_frozen.py)
  queries/e5/      실험 E5의 bronze Q4 (DuckDB만, 동결, ADR-031)
  engines/         엔진별 실행기. 파일 하나 = 엔진 하나 (duckdb_engine.py, athena_engine.py, postgres_engine.py, snowflake_native.py)
                   예외: common.py = 엔진과 상관없는 공용 함수 (결과 해시, 순서 섞기, 중앙값 요약, git 정보, 결과 추가)
                   예외: duckdb_profile.py = DuckDB 쿼리 프로파일 1회 기록 (읽은 파일·행, 측정과 따로, ADR-031 결정 3)
                   예외: duckdb_tables.py = DuckDB가 읽을 테이블 준비 (로컬 사본·S3 위치, 뷰 SQL). duckdb_engine.py·duckdb_profile.py가 함께 쓴다
  layouts/         벤치마크 테이블 생성 SQL. 레이아웃마다 폴더 하나 (silver_day = 규모별 고정 테이블, 5단계 변형 테이블)
  config/          실행 설정 (규모, 반복, 콜드/웜, 비용 환산 기준)
  fetch_tables.py  규모별 고정 테이블을 S3에서 data/bench/로 받는다 (DuckDB 로컬 사본·PG 적재용)
  check_repro.py   같은 설정 두 회차의 중앙값 비교 (로컬 5% / Athena 15%, ADR-028), 판정을 repro_<시각>.jsonl로 기록
  ec2/             측정용 EC2 절차 (5·6단계 한 세션, 2차 범위): setup.sh(레이아웃 6개 × S·M + silver_day L 사본, PG 설정·M·L 적재), run_session.sh(3회차 → 재현성 판정 → 근거 기록을 이어서, 단계마다 S3에 올림), run_round.sh(한 회차 + 환경 기록 env_*), evidence.sh(구조·프로파일·PG EXPLAIN), README.md. 1차에만 쓴 것: pg_default.sh(PG 기본값), s3_compare.sh(DuckDB 로컬 vs S3)
  check_consistency.py  결과 파일에서 같은 규모·쿼리의 엔진 간 결과 해시 비교, 판정을 consistency_<시각>.jsonl로 기록 (불일치면 종료 코드 1)
  make_layout_tables.py  5단계 변형 테이블을 bench/layouts/<레이아웃>/<규모>.sql 순서대로 한 번에 만들고 결과를 data/layout_records/에 (--allow-cloud, 사람이 실행)
  insert_hourly.py E2 변형 테이블 silver_hourly를 1시간 구간씩 INSERT로 채운다 (ADR-031, --allow-cloud, 사람이 실행)
  write_pyiceberg_tables.py  2차 변형 테이블 silver_day_rg24(E2 행 그룹 통제)·silver_day_sorted(E3)를 silver_day 사본에서 DuckDB → PyIceberg로 만든다 (ADR-033, --allow-cloud, 사람이 실행. 의존성은 requirements-write.txt)
  inspect_files.py 로컬 사본의 파일·행 그룹(created_at·repo_id 범위)·칸별 크기 기록 → files_*.jsonl (쿼리 실행 없음, 시간 칸 없음, ADR-031 결정 3). SQL은 inspect/
  pg_load.py       로컬 사본을 PostgreSQL 스키마 <레이아웃>_<규모>_<heap|index>에 적재, 적재·인덱스 시간과 크기 기록
  results/         측정 결과 JSONL (추가만, 수정·삭제 금지)
  report/          결과 → 표/그래프. direction.py = 불안정 칸 방향 확정(ADR-032). layout_report.py(5단계, 계산은 layout_calc.py, 실험 정의는 layout_experiments.py) → report/output/phase5_layout.md·phase5_<실험>.png,
                   engine_report.py(6단계, 계산은 engine_calc.py, 표 조각은 engine_markdown.py) → report/output/phase6_engines.md·phase6_<규모>.png(웜)·phase6_<규모>_cold.png. 손익분기 가정은 config/breakeven.toml
                   dashboard_data.py → report/output/second_round/dashboard.json (대시보드 Benchmark 탭용, ADR-035. 결과 파일과 다르면 테스트 실패)
                   readme_charts.py(글은 readme_charts_text.py) → dashboard.json에서 README 그림 readme_*.png(영어)·readme_*.ko.png(한국어)
  CACHES.md        엔진별 캐시와 콜드 상태 만드는 방법 (실제 확인한 내용만)
infra/terraform/   AWS 리소스 (측정용 EC2 모듈 포함)
  bootstrap/       Terraform state 버킷 (로컬 state, 한 번만 apply, ADR-020)
  main/            운영 리소스 (S3 backend): raw 버킷(import), lake 버킷, Glue DB·raw 외부 테이블, Athena workgroup, Budgets, 수집 Lambda·일정, 매일 작업 네트워크(VPC·NAT 인스턴스)·MWAA 역할·코드 버킷, 측정용 EC2(create_bench_ec2), Grafana 읽기 역할·workgroup(grafana.tf)
docs/
  phase0-design.md
  adr/
  architecture/    README 구성도. architecture.py(Diagrams)가 PNG 두 개(영어·한국어)를 만든다. 구성이 바뀌면 함께 다시 만든다
  spike/           1단계 스파이크 결과
bench/spike/       1단계 스파이크용 측정 스크립트 (크기표 등)
```

## 4. 코드 규칙

**단순성**
- Python 3.12, 표준 라이브러리 우선. 의존성을 추가하면 PR 설명에 이유를 한 줄 적는다.
- 같은 패턴이 세 번 나오기 전에는 추상화(베이스 클래스, 플러그인 레지스트리, 데코레이터)를 만들지 않는다. 엔진 실행기 3개는 비슷해 보여도 각각 독립 함수로 둔다.
- 함수는 한 가지 일만 한다. 파일이 300줄을 넘으면 분리를 제안한다.
- 메타프로그래밍, 동적 import, 암묵적 전역 상태를 쓰지 않는다.
- SQL은 문자열 조합으로 만들지 않고 `.sql` 파일로 분리한다.

**PR**
- PR 하나 = 목적 하나. 기능 추가와 리팩터링을 섞지 않는다.
- PR 설명 형식: 무엇을 / 왜 / 어떻게 검증했나 / 리뷰어가 특히 봐야 할 곳 / 해당 단계 완료 기준 체크리스트.
- 설계 결정이 필요한 지점을 만나면 임의로 정하지 말고 PR 설명에 "결정 필요" 섹션으로 남긴다.

**문서 언어 (2026-12-06 결정)**
- ADR(`docs/adr/`), 결과 분석 문서(`docs/phase*-results.md`), 설계 문서(`docs/phase0-design.md`), `bench/ec2/README.md`, `orchestration/mwaa/README.md`, 이 파일(`CLAUDE.md` → `CLAUDE.en.md`), 런북(`docs/runbooks/`, `remove-snowflake.md` 제외), `docs/pipeline` 문서는 한국어가 원본이고 영어판을 같은 이름의 `.en.md`로 둔다 (`pipeline.md`만 반대로 영어 원본 + `pipeline.ko.md`). README는 `README.md` 영어, `README.ko.md` 한국어.
- 이 문서를 새로 쓰거나 고치면 **같은 PR에서 다른 언어판도 함께** 고친다. 새 ADR은 `docs/adr/README.md` 목록에도 한 줄 추가한다.
- 영어판 파일 맨 위에 다른 언어판 링크 한 줄을 둔다. 숫자는 원본과 같아야 한다 (단위 표기만 바꿈).
- 자동 생성 리포트(`bench/report/output/`)는 한국어 그대로 둔다.

**테스트·품질**
- `ruff check`, `ruff format --check`, `sqlfluff lint` 통과
- 새 로직에는 pytest를 추가한다
- dbt 모델 변경 시 XS 규모(1시간)로 `dbt build` 통과

## 5. 벤치마크 규칙 (가장 엄격하게 지킨다)

1. `bench/queries/v1/`은 **동결**이다 (2026-11-29, `FROZEN.json`과 테스트가 지킨다). 수정이 필요하면 `v2/`를 만들고 ADR을 쓴다.
2. `bench/results/`는 추가만 한다. 기존 결과를 수정·삭제하지 않는다.
3. 결과 행마다 자동 기록: 엔진·버전, 하드웨어, 데이터 위치, Iceberg 스냅샷 ID, 레이아웃 ID, 규모, 콜드/웜, 반복 번호, git SHA, 타임스탬프.
4. **결과 캐시는 어떤 측정에서도 쓰지 않는다.**
5. 콜드 5회, 웜 5회(웜업 1회 제외). 대표값은 중앙값, 최소·최대도 기록한다 (ADR-030. 2026-12-05 결과까지는 콜드 3회). 두 설정의 차이가 재현성 임계값 안이면 "차이 없음"으로 쓴다. 재현성 판정에 실패한 칸(불안정)은 모든 회차에서 같은 쪽으로 1.3배 넘게 다를 때만 방향 결론을 쓰고, 크기는 회차별 범위로만 적는다 (ADR-032). 2차 측정은 1회차를 예열로 빼고 2·3회차로 판정한다 (ADR-033).
6. 쿼리 순서는 라운드마다 섞는다. 엔진을 동시에 실행하지 않는다.
7. 엔진 간 결과(행 수 + 정렬 후 해시)가 다르면 그 측정은 무효로 표시하고 원인을 조사한다.
8. 수치를 손으로 옮기지 않는다. 표와 그래프는 `bench/report/`가 결과 파일에서 생성한다.
9. 레이아웃 실험은 엔진을 고정하고 저장 방식만, 엔진 비교는 테이블을 고정하고 엔진만 바꾼다. 한 실험에서 섞지 않는다.
10. 고정 기간은 2026년 7월(UTC, ADR-016). 규모 XS/S/M/L = 07-22 14시 / 07-22 / 07-20\~26 / 07-01\~30.
11. 비용: Athena는 스캔 TB × $5(쿼리당 최소 10MB). DuckDB·PG는 측정에 쓴 EC2(m7i.xlarge) 시간당 요금 × 실행 시간 (요금과 조회 날짜는 `bench/config/`). Snowflake 기준값은 크레딧 × 실행 시간(60초 최소 과금 반영). 원본 숫자(실행 시간, 스캔 바이트)도 함께 저장한다. 로컬 사본 전송 비용은 같은 리전이라 0임을 기록한다.
12. PostgreSQL은 힙(인덱스 없음)과 인덱스(`created_at` BRIN, `repo_id` B-tree) 두 레이아웃으로 측정하고, 인덱스 생성 시간과 크기를 기록한다.
13. Snowflake 기준값은 엔진 비교 표와 분리해 "이전 구조"로 표시한다.
14. 노트북에서 잰 시간은 `bench/results/`에 남기지 않는다. 시간 측정이 아닌 저장 구조·프로파일 기록(`files_*`, `explain_duckdb_*`)은 노트북에서 만들어도 남길 수 있다 (2026-12-06 결정, 프로파일의 latency는 참고용). 결과 행의 하드웨어 칸에 인스턴스 종류와 디스크 설정(gp3 100GB, 1차까지는 50GB. 3,000 IOPS, 125MB/s)을 기록한다.

## 6. 비용·클라우드 안전 규칙

- 클라우드 리소스는 Terraform으로만 만든다. 콘솔 수동 생성 금지.
- 비용이 드는 명령(`terraform apply`, Athena 벤치마크 실행, MWAA 배포)은 에이전트가 **직접 실행하지 않는다.** 명령을 PR이나 메시지에 적어 사람이 실행한다.
- 클라우드 엔진 대상 벤치마크는 `--allow-cloud` 플래그 없이 실행되지 않게 한다.
- 측정용 EC2는 측정할 때만 만든다. user data에 자동 종료(기본 3시간)를 넣고, 끝나면 `terraform destroy`로 디스크까지 지운다. Spot은 쓰지 않는다.
- bronze(JSON) 대상 Athena 쿼리는 비용이 몇 배로 튄다. bronze 실험은 DuckDB 로컬 사본으로 한다.
- Athena workgroup에는 쿼리당 스캔 상한, 계정에는 Budgets 알림을 둔다.
- 비밀값은 코드·로그·결과 파일에 남기지 않는다. CI의 AWS 접근은 OIDC로 한다.

## 7. 범위 밖 (하지 않는 것)

- Streamlit과 Claude 인사이트에 새 기능 추가 (예외: Benchmark 탭 ADR-035, 지난 인사이트 날짜 선택 ADR-037)
- Trino, Spark 도입. Snowflake를 기준값 측정 외 용도로 사용
- 요청받지 않은 엔진, 카탈로그, 실험 추가 (E6 스냅샷 누적 실험은 제외됨)
- 측정 대상 코드의 성능 최적화

## 8. 자주 쓰는 명령 (구현하면서 채운다)

```bash
make dbt-build SCALE=XS
make fetch LAYOUT=silver_day SCALE=s   # 고정 테이블 로컬 사본 받기 (노트북은 XS·S만, M은 EC2에서)
make bench ENGINE=duckdb LAYOUT=silver_day SCALE=M   # EC2 정식 측정은 ARGS=--official. 노트북 결과는 data/bench_dev_results/
make bench ENGINE=athena LAYOUT=silver_day SCALE=s ARGS=--allow-cloud   # Athena는 비용 발생, --allow-cloud 필수
make fetch LAYOUT=bronze_day SCALE=s && make bench ENGINE=duckdb LAYOUT=bronze_day SCALE=s   # 5단계 변형 테이블도 같은 방법 (silver_nopart·silver_hourly·bronze_day, ADR-031)
python bench/check_consistency.py data/bench_dev_results   # 엔진 간 결과 해시 비교 (정식: bench/results --write bench/results)
python bench/pg_load.py --layout silver_day --scale s --pg-layout heap   # PG 적재 (index도 따로). 접속은 PGHOST·PGUSER·PGPASSWORD·PGDATABASE 환경 변수
make bench ENGINE=postgres LAYOUT=silver_day SCALE=s ARGS="--pg-layout heap"   # 1차 정식은 M × Q1~Q3: --queries q1_trending_repos q2_contributor_retention q3_language_trends
python bench/make_layout_tables.py --layouts silver_hourly bronze_day --scales s m --allow-cloud   # 변형 테이블 한 번에 만들기 (Athena 비용, 사람이 실행)
python bench/insert_hourly.py --scale s --allow-cloud   # E2 silver_hourly 채우기 (Athena 비용, 사람이 실행. 빈 테이블은 bench/layouts/silver_hourly/<규모>.sql 1/4)
python bench/write_pyiceberg_tables.py --layouts silver_day_rg24 silver_day_sorted --scale s --allow-cloud   # 2차 변형 테이블 (S3·Glue에 씀, 사람이 실행. silver_day 사본을 먼저 fetch)
python bench/inspect_files.py --layout silver_hourly --scale s --write   # 파일·행 그룹 구조 기록 (사본을 먼저 fetch)
python bench/engines/duckdb_profile.py --layout silver_nopart --scale s --write   # 쿼리가 실제로 읽은 파일·행 (프로파일 1회)
python bench/engines/duckdb_engine.py --layout silver_day --scale xs --data-location s3 --allow-cloud   # S3 직접 읽기 (ADR-011 로컬 vs S3, 결과 duckdb_s3_*)
make report   # = layout_report.py + engine_report.py [--since <run_id>] [--until <run_id>] [--rounds r1.txt r2.txt ...]. 결과 파일에서 5·6단계 표·그래프를 다시 만든다 (--until = 그 run_id부터 빼기, --rounds = 방향 확정 판정 ADR-032). 판정 파일도 같은 구간만 읽는다. 2차는 --since <첫 run_id> --rounds r2.txt r3.txt --out bench/report/output/second_round
python bench/report/dashboard_data.py   # 대시보드 Benchmark 탭이 읽는 JSON 다시 만들기 (ADR-035)
python bench/report/readme_charts.py   # README "What I tested" 그림 다시 만들기 (dashboard_data.py 다음에. 글꼴 fonts-nanum 필요)
make lint test
pip install -r requirements-dev.txt && ruff check . && ruff format --check . && pytest   # CI의 python 작업과 같음 (v1 파일 6개는 pyproject.toml에서 제외)
python ingestion/check_hour_sizes.py 2026-07   # 한 달치 시간별 파일 크기·누락 확인 (다운로드 없음)
```

## 9. 단계별 완료 기준

현재 단계: **5·6단계 2차 측정 완료 (2026-12-26, ADR-033)**, 결과 `docs/phase5-6-second-round-results.md`. 1차 완성선은 7단계까지 완료(2026-12-12). 5·6단계 1차 결과(2026-12-06): `docs/phase5-layout-results.md`, `docs/phase6-engine-results.md`. 4단계 측정 해석: `docs/phase4-repro-results.md`. 1단계 결과: `docs/spike/phase1-results.md`

| 단계 | 핵심 완료 기준 |
|---|---|
| 0 설계 고정 ✅ | ADR 001\~015, 쿼리 목록 확정 (1단계 중 ADR 016\~019 추가) |
| 1 스파이크 ✅ | 설계 문서 §7 체크리스트 12개 전부 결과 기록, 7월 데이터 크기표, silver 크기 판단, CACHES.md. AWS·EC2 항목은 `infra/terraform/spike/`로 |
| 2 클라우드 + CI ✅ | Terraform(S3 state, 스캔 상한·Budgets 포함, 측정용 EC2 모듈), 기존 EventBridge 가져오기(Lambda는 3단계에 새로, ADR-020), CI(lint·pytest·plan, OIDC) |
| 3 파이프라인 마이그레이션 ✅ | **Snowflake 기준값 먼저 측정**, bronze→silver→gold, dbt tests·멱등성, 노트북 없이 매일 작업 동작, Streamlit 동일 동작, Snowflake 완전 제거 |
| 4 벤치마크 하네스 ✅ | 쿼리 v1 동결, 설정 기반 실행, 메타데이터·정합성 자동화, 재현성 검증(EC2: 38/44, 6단계 첫 측정에서 재확인, ADR-030) |
| 5 레이아웃 실험 (1·2차 ✅) | 1차: E1·E2·E4·E5 × DuckDB, E1·E4 × Athena (S·M) / 2차: E3, E2 행 그룹 통제(`silver_day_rg24`), L (ADR-033) |
| 6 엔진 비교 (1·2차 ✅) | 1차: DuckDB·Athena × Q1\~Q7 × S·M + PG(힙·인덱스) × Q1\~Q3 × M / 2차: L 추가, PG M 전 쿼리·L Q1·Q5·Q6 (ADR-033) |
| 7 마무리 | README, 깨끗한 EC2에서 재현, 리소스 정리 |

작업을 마칠 때는 해당 단계 완료 기준 중 무엇을 충족했고 무엇이 남았는지 PR 설명에 체크리스트로 적는다.
