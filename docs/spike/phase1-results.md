# 1단계 스파이크 결과

> 설계 문서 §7 체크리스트 12개의 "됨 / 안 됨 / 대안 / 미확인" 기록.
> 시작: 2026-11-22. 실제 확인한 내용만 적는다. 추정은 "추정"이라고 표시한다.

## 0. 설계를 바꾼 발견 → ADR-016으로 결정됨 (2026-11-22)

### 0-1. 2026년 10월 GH Archive 데이터가 불완전함 → **결정: 고정 기간을 2026년 7월로 변경 (ADR-016). 처음엔 8월로 정했으나 8월 실측(§2-1)에서 17일 이후 불안정 확인**

출처: gharchive.org issue #326 (2026-10-30, CNCF DevStats 작성, 메인테이너 답변 없음, 미해결).

| 구간 | 시간당 이벤트 (보고된 값) |
|---|---|
| 2026-06-15 12시 | 162,822 |
| 2026-10-01 12시 | 92,323 |
| 2026-10-15 12시 | **3,191** (급락, 15시 파일은 push 0) |
| 2026-10-22 12시 | 55,755 |
| 2026-10-26 | 전환 구간 (일 평균 약 34k/시간) |
| 2026-10-27 \~ 30 | **약 3,000 \~ 4,900** |

- 보고자 추정 원인: 크롤러가 폴링 한 번에 100건 페이지 하나만 받아서 나머지가 유실됨. 2026년 9\~10월에는 PushEvent 자체가 크게 줄었다는 분석도 있음.
- 대안 후보 (사람이 결정):
  1. 고정 기간을 10월 1\~25일로 줄임. 단, 10-15 급락은 남는다.
  2. 고정 기간을 더 이른 달로 옮김 (예: 2026년 6월. 아래 샘플 시간 기준 시간당 약 16만 건). → 선택: 7월.
  3. OpenDigger 미러 `gharchive.open-digger.cn` 사용. 같은 파일명 규칙, **2026-09-06부터만** 있음, 완전성 보장 없음. 한 시간 비교에서 GH Archive보다 약 8배 많았다는 보고가 있음.
- 영향: ADR-009(기간), §7 #12(누락 확인), §5 "silver가 너무 작을 위험" 판단.

### 0-2. `payload.labels`는 "이번에 붙인 라벨"이 아니라 "PR의 현재 라벨 전체"임 → **결정: 펼치기는 유지, Q4는 라벨별 `count(distinct repo_id, pr_number)` (ADR-016)**

- 기존 `int_pr_labels.sql`은 `labeled` 이벤트마다 `payload.labels` 전체를 펼친다.
- 실측 결과 `payload.labels`는 PR에 붙어 있는 라벨 전체이고, 이번에 붙인 라벨은 `payload.label`(단수)에 따로 있다 (아래 #5).
- 그래서 라벨을 3개 붙이면 첫 라벨은 3번, 둘째는 2번 집계된다. 기존 마트도 같은 방식이었으므로 Snowflake 기준값과 비교하려면 정의를 유지해야 하고, "라벨 사용 횟수"라는 의미를 원하면 `payload.label`로 바꿔야 한다.
- 기존 마트의 `unique_prs = count(distinct event_id)`도 PR이 아니라 라벨 이벤트를 센다.
- 검토한 선택지: (a) 기존 정의 유지 (b) `payload.label` 기준 (c) 펼치기 유지 + PR 수로 순위. (c)를 선택했다. 근거는 ADR-016.

## 1. 체크리스트

| # | 항목 | 결과 | 근거 / 다음 할 일 |
|---|---|---|---|
| 1 | MWAA Serverless: dbt-core + dbt-athena가 250MB 안에 들어가는가 | **됨** (비압축 106MB, zip 28MB, 워커에서 `dbt-core 1.12.0 protobuf 6.33.6`로 실행 확인 2026-11-28) | pip 그대로 280MB → 실험용 파서 바이너리(145MB)·stub·사전 설치 패키지 제거. 사전 설치 protobuf 4.25.8 충돌 → 하위 프로세스 실행 필수. 아래 "#1\~3 상세" |
| 2 | MWAA Serverless: 인터넷 없이 Athena·Glue·S3 호출 | **기본 네트워크: 안 됨 (S3·STS만 됨, Athena·Glue 연결 타임아웃). 사설 VPC + 엔드포인트: 됨** | 인터넷은 두 경우 모두 없음. VPC 고정비가 생김 → ADR-003 판단 자료. 아래 "#1\~3 상세" |
| 3 | dbt_utils를 미리 포함해 `dbt deps` 없이 실행 | **됨** (워커에서 `dbt build` PASS 4: Iceberg 모델 165,773행 22.4초 + 테스트 3개, 전체 28.4초) | 사설 VPC + 엔드포인트 필요(#2). dbt-athena는 Iceberg 테이블에 고유 경로가 필요 → `s3_data_naming: schema_table_unique` (3단계 dbt 설정에도 적용) |
| 4 | Snowflake 계정 상태와 7월 데이터 완전성 | **됨. 7월 없음.** `GH_ARCHIVE.RAW.RAW_EVENTS`에는 2026-06-15 00:00 \~ 06-30 17:59, 16일, 55,746,846행만 있음. 웨어하우스(COMPUTE_WH, X-Small)는 동작함. 트라이얼 종료, 카드 등록(사용량 과금) | **결정 (2026-11-22): 7월 M(07-20\~26)을 v1 스테이지에서 별도 테이블(예: `GH_ARCHIVE.BENCH.RAW_EVENTS_JULY`)에 1회 적재**해 다른 엔진과 같은 데이터로 Q1\~Q4 기준값을 잰다. 기존 `RAW.RAW_EVENTS`에는 섞지 않는다. 시점은 3단계 초반(Q1\~Q4 SQL 확정 후). 계정은 카드 등록 상태라 사용량 과금 → `AUTO_SUSPEND = 60` |
| 5 | PR 라벨 위치 | **됨: `payload.labels` (최상위)** | 아래 "#5 상세" |
| 6 | Athena MERGE의 merge-on-read와 OPTIMIZE | **MERGE: 위치 삭제 파일 생성 (됨). OPTIMIZE: 데이터는 합치지만 삭제 파일이 남음 (매달린 삭제 파일). 파티션 전체 DELETE는 삭제 파일 없이 처리** | 아래 "#6·#7 상세". 결정됨: 하루 파티션 교체 (ADR-007 §2) |
| 7 | Athena CTAS `ORDER BY`로 파일별 repo_id 범위가 좁아지는가 | **안 됨** → 대안(DuckDB 정렬 → PyIceberg 쓰기) | 정렬한 테이블도 세 파일 모두 repo_id 최대값이 약 13.09억으로 범위가 겹침. E3는 2차 범위 |
| 8 | 로컬 사본 방식 (MinIO 미러 / DuckDB 경로 이동) | **됨 (두 방식 모두). 추천: 파일 복사 + `allow_moved_paths` + `version` 지정** | 아래 "#8·#9 상세". Athena가 쓴 메타데이터로 3단계 이후 한 번 더 확인 |
| 9 | DuckDB가 Glue 카탈로그 또는 메타데이터 경로로 silver를 읽는가 | **메타데이터 경로 방식: 됨** (S3 호환 서버 기준) / Glue 연동: 미확인 | Glue는 AWS 필요. 대안(메타데이터 경로 직접 지정)이 동작하므로 Glue 연동은 없어도 된다 |
| 10 | PostgreSQL 적재 방법·시간·인덱스 | **됨 (EC2, S 규모)**: COPY 4.8초, 힙 444MB, BRIN 0.4초·32kB, B-tree 1.1초·37MB | 아래 "#10·#11 상세". L은 `/tmp`(메모리 기반, 약 8GB) 대신 디스크나 하루씩 적재 |
| 11 | 엔진별 콜드 상태와 결과 캐시 끄기 | **됨 (EC2)**: DuckDB = OS 캐시 비우기 + 새 프로세스, PG = 재시작 + OS 캐시 비우기 | `bench/CACHES.md`. 미해결: PG 콜드 읽기(약 210MB/s)가 디스크 실측(133MB/s)보다 빠른 이유 |
| 12 | 2026년 7월 raw 파일 누락 | **됨**: GH Archive 744/744, S3도 744/744·크기 일치 (노트북에서 채움) | S3에는 원래 `month=06`까지만 있었음 (v1 수집 중단). `download_hours.py` → `stage_s3_layout.py` → `aws s3 sync` → `compare_s3_raw.py` |

### #1\~3 상세 (MWAA Serverless, 2026-11-28)

도구: `bench/spike/mwaa/` (build.sh, run_dbt.py, 최소 dbt 프로젝트, workflow.yaml), `infra/terraform/spike/mwaa.tf` (`create_mwaa = true`).

| 확인 | 결과 |
|---|---|
| pip 그대로 (dbt-core 1.12.0 + dbt-athena 1.11.2, cp312 manylinux) | 280MB → 한도 250MB 초과 |
| 가장 큰 파일 | `bin/dbt-core-experimental-parser` 145MB. dbt-core 1.12의 필수 의존성이지만 `--v2-parser` 플래그를 쓸 때만 실행됨 (`dbt/parser/fusion.py`) |
| 제거 후 | 비압축 106MB, zip 28MB. 제거: 실험용 파서, `boto3-stubs`·`botocore-stubs`, 사전 설치본이 우선인 boto3·botocore·s3transfer·pyyaml |
| 함정 1 | `mypy_boto3_athena`는 이름과 달리 dbt-athena가 실행 중 import함 → 남겨야 함 |
| 함정 2 | 사전 설치 Airflow 3.0.6의 protobuf 4.25.8이 번들(protobuf 6.33)보다 우선 → 작업 프로세스 안에서 dbt 실행 시 `MessageToJson() got an unexpected keyword argument 'always_print_fields_with_no_presence'`로 실패 (protobuf 4.25.8 + boto3 1.43.1 venv에서 재현) |
| 해결 | `PYTHONPATH=dbt_lib`를 준 하위 프로세스에서 dbtRunner 실행 → 같은 venv에서 `dbt ls` 성공 |
| 번들과 Airflow 3.0.6 constraints 버전 차이 | 35개 (protobuf, pydantic, click, networkx 등). 하위 프로세스 방식이라 영향 없음 |

#### 워커 실행 기록 (2026-11-28)

| 실행 | 네트워크 | 결과 | 원인 / 조치 |
|---|---|---|---|
| 1 | 서비스 기본 (VPC 없음) | 실패 | Athena·Glue 연결 타임아웃 (S3·STS는 됨, 인터넷 없음). `/tmp` 쓰기 거부 (PermissionError) |
| 2 | 사설 VPC + 엔드포인트 | 실패 | 쓸 수 있는 곳이 코드 폴더(`/usr/local/airflow/dags`)로 잡혀 작업 폴더가 원본과 겹침 → 원본 삭제 (스파이크 코드 버그). Glue는 apply 직후라 엔드포인트 준비 전 타임아웃 |
| 3 | 사설 VPC + 엔드포인트 | 실패 | STS·S3·Athena·Glue 모두 0.1초 안. dbt 1.12.0 / protobuf 6.33.6 실행, parse 성공. 모델 생성에서 dbt-athena 오류: Iceberg 테이블은 고유 위치 필요 → `s3_data_naming: schema_table_unique` |
| 4 | 사설 VPC + 엔드포인트 | **성공** | `dbt build` PASS=4: `spike_mwaa_hour` 165,773행(22.4초), not_null 2개·unique 1개 통과. dbt 전체 28.4초, 워커 준비 포함 작업당 약 4\~5초 대기 |

워커 환경 사실 (문서에 없거나 문서끼리 다른 것):
- 쓸 수 있는 곳: `/usr/local/airflow/dags`, `/var/tmp`, `/dev/shm`. `/tmp`는 쓰기 거부.
- 사전 설치: protobuf 4.25.8, pydantic 2.11.7, jinja2 3.1.6, boto3 1.43.1. Python 3.12.16 (`/opt/mwaa-serverless-venv`).
- 기본 네트워크는 S3·STS만 닿는다. Athena·Glue를 쓰려면 사설 VPC(서브넷 2개, `use1-az3` 제외)와 인터페이스 엔드포인트가 필요하다. 엔드포인트는 만든 직후 몇 분간 응답하지 않을 수 있다.
- YAML의 `execution_timeout`은 정수 불가(timedelta 요구), `catchup`은 무시된다.

네트워크 비용 (24시간 유지 시, us-east-1 대략값): 인터페이스 엔드포인트 6개 × 2 AZ 약 $88/월, 3개(athena·glue·sts)로 줄이면 약 $44/월, NAT 게이트웨이 1개 약 $33/월 + 데이터, NAT 인스턴스(t4g.nano) 약 $7/월. 매일 작업의 인사이트 단계(Claude API)는 인터넷이 필요하므로 엔드포인트만으로는 부족하고 NAT가 필요하다. 같은 VPC는 여러 워크플로·프로젝트가 공유할 수 있다.

설계 영향 → **ADR-003 승인 (2026-11-28): MWAA Serverless + 사설 VPC + NAT 인스턴스 (월 약 $8), 3단계에서 NAT 경로 확인 실패 시 GitHub Actions.** dbt는 PythonOperator → 하위 프로세스 방식으로 고정한다. dbt-core를 올릴 때마다 zip 크기(실험용 파서 같은 대형 의존성)와 사전 설치본 충돌을 다시 확인해야 한다.

### #5 상세

샘플: 로컬 `sample_hour.json.gz` = **2026-06-15 14시 UTC**, 158,388행 (GitHub Events API 변경 이후 파일).

- `PullRequestEvent` 664건, 액션: opened 236, merged 202, labeled 187, assigned 17, closed 14, unlabeled 6, reopened 2.
- `labeled`/`unlabeled` 이벤트의 payload 키: `action, label, labels, number, pull_request` (193건 모두 동일).
- `payload.pull_request` 키: `base, head, id, number, url`만 남음. **`pull_request.labels`는 없음** (2025-10-07 Events API 변경).
- `payload.label`(단수) = 이번에 붙이거나 뗀 라벨. `payload.labels` = PR의 현재 라벨 전체 (labeled 187건 중 145건이 2개 이상).
- `unlabeled` 2건은 `label`이 null이고 `labels`가 비어 있음.
- 결론: 기존 모델 경로 `payload:labels`, `payload:pull_request:number`는 지금 데이터에서도 유효. 의미 문제는 0-2.

### #8·#9 상세

환경: 노트북의 Claude 작업용 Linux VM (2코어, 3GB RAM). sudo·Docker·MinIO 다운로드는 막혀 있어 S3 호환 서버로 moto를 썼다.
DuckDB 1.5.5 + PyPI 확장 패키지(`duckdb-extension-iceberg`, `-httpfs`, `-avro`, 모두 1.5.5). iceberg 확장은 avro 확장이 필요하다.
테스트 테이블: PyIceberg로 `s3://gh-archive-lake/warehouse/gh/silver_events`에 만든 silver 7칸, `day(created_at)` 파티션, 6월 샘플 1시간 158,388행.

| 방식 | 결과 |
|---|---|
| A. S3 호환 서버에 같은 버킷 이름으로 두고 DuckDB S3 엔드포인트만 교체 (`create secret ... endpoint, url_style 'path', use_ssl false`) + 메타데이터 파일 경로 | **됨** (158,388행). MinIO 미러 방식과 같은 원리. 로컬에 S3 호환 서버를 띄워야 한다 |
| B1. 파일만 로컬로 복사, 메타데이터 파일 경로, 옵션 없음 | 안 됨. 메타데이터 안의 manifest 경로가 `s3://...`라 원래 S3로 접속을 시도 |
| B2. 로컬 메타데이터 **파일** 경로 + `allow_moved_paths=true` | 안 됨. 이 옵션은 테이블 **디렉터리**를 받는다 |
| B3. 테이블 디렉터리 + `allow_moved_paths=true` | 안 됨. Glue·SQL 카탈로그는 `version-hint.text`를 만들지 않아 버전을 모름 |
| B4. B3 + `unsafe_enable_version_guessing` | 됨. 다만 이름대로 안전하지 않은 옵션 (최신 메타데이터 파일을 추측) |
| **C1. 테이블 디렉터리 + `allow_moved_paths=true` + `version='<메타데이터 파일 이름에서 .metadata.json 뺀 것>'`** | **됨. 추천.** 서버가 필요 없고, 버전을 고정하므로 벤치마크 재현성(스냅샷 고정)과 맞는다 |
| C3. `version-hint.text`를 직접 써 넣고 테이블 디렉터리 | 됨. C1의 대안 |

- `iceberg_metadata(dir, allow_moved_paths=true)`로 파일별 행 수·상태를 볼 수 있다 (E1·E2 근거 자료로 사용 가능). `iceberg_snapshots`는 `allow_moved_paths`를 받지 않으므로 스냅샷 ID는 메타데이터 JSON에서 직접 읽는다.
- ~~남은 확인: Athena가 쓴 테이블(3단계 이후)로 C1을 다시 확인.~~ 2026-11-29 확인: Athena CTAS로 만든 고정 테이블(ADR-029) XS·S를 `bench/fetch_tables.py`로 받아 C1으로 읽음 (행 수 165,773 / 3,927,554 일치). 노트북 실제 OS(§3 결정 필요)에서 확장 설치 확인.

### #6·#7 상세 (Athena, 2026-11-22, workgroup `gh-archive-spike`)

SQL: `bench/spike/athena/`. 데이터: S3 raw 2026-07-22 (노트북에서 올림).

**#6 MERGE·OPTIMIZE·VACUUM**

| 단계 | 결과 | 시간 / 스캔 |
|---|---|---|
| CTAS 0\~11시 → Iceberg (`day(created_at)` 파티션) | 데이터 파일 1개, 1,972,571행, 41.7MB | 5.5초 |
| MERGE 10\~13시 (10·11시는 UPDATE, 12·13시는 INSERT) | 데이터 파일 +1, **위치 삭제 파일 +1 (337KB)**, 삭제 표시 329,270행. 행 2,312,345 = 고유 event_id 2,312,345 (중복 없음) | — |
| OPTIMIZE (어제 파티션 형태, BIN_PACK) | 데이터 파일 1개, 2,312,345행, 49.0MB. **삭제 파일 1개, 329,270건이 메타데이터에 그대로 남음** | 6.3초 / 52.4MB |
| VACUUM (보관 60초로 줄여서) | 옛 데이터 파일 2개는 S3에서 지워짐. **삭제 파일(337KB)은 남음**: 현재 스냅샷의 매니페스트가 계속 참조 | — |
| 하루 파티션 전체 DELETE | **삭제 파일 생성 없이** 데이터 파일 0, 삭제 파일 0. 남아 있던 매달린 삭제 파일도 정리됨 | — |

- Athena의 `$files`는 데이터 파일만 보여 준다. 삭제 파일은 `$snapshots`의 summary(`total-delete-files`, `total-position-deletes`)와 `$manifests`로 확인했다.
- 해석: Iceberg의 알려진 "매달린 삭제 파일(dangling delete)" 문제. 데이터 재작성은 더 이상 살아 있는 데이터 파일을 가리키지 않는 삭제 파일을 지우지 않는다. Iceberg 1.6.1부터 `rewrite_position_delete_files`로 해결하지만, Athena는 Iceberg 1.4.2 기반이고 이 절차를 SQL로 제공하지 않는다.
- **결정됨 (2026-11-28, ADR-007 §2): 하루 파티션 교체(DELETE 파티션 → INSERT).** 매일 MERGE + OPTIMIZE로는 삭제 파일이 하루 1개씩 영구히 쌓인다. 검토한 후보:
  1. GH Archive 이벤트는 바뀌지 않으므로, 증분 구간이 겹치지 않게 해서 MERGE가 UPDATE할 행 자체를 없앤다 (삭제 파일이 생기는지 3단계에서 확인).
  2. **하루 파티션 전체를 지우고 다시 넣는 방식** (`DELETE` 파티션 전체 → `INSERT`). 이번에 삭제 파일 없이 처리되는 것을 확인했다. 재실행해도 중복이 없다.
- 벤치마크 테이블(7월 고정)은 한 번에 만들고 MERGE하지 않으므로 영향이 없다. 단 E2에서 파일 수를 셀 때 삭제 파일을 따로 센다.

**#7 CTAS `ORDER BY repo_id`**

7월 22일 하루 전체(3.93M행)를 raw에서 CTAS. 정렬 있는 쪽 7.4초 / 475.6MB 스캔.

| 레이아웃 | 파일 수 | 파일별 repo_id 최소 | 파일별 repo_id 최대 |
|---|---|---|---|
| 정렬 없음 | 3 | 3,314 · 5,625 · 10,664 | 약 13.09억 (세 파일 모두) |
| 정렬 있음 | 3 | 3,314 · 37,448,451 · 92,577,373 | 약 13.09억 (세 파일 모두) |

- 정렬한 쪽도 파일 범위가 거의 통째로 겹친다. 파일 단위 건너뛰기에 쓸 수 없다. Athena가 여러 작업자에게 나눠 쓰면서 전체 정렬 순서가 파일 단위로 유지되지 않는 것으로 보인다 (원인은 추정).
- 파일 안에서 정렬됐는지(Parquet 행 그룹 통계)는 확인하지 않았다.
- 결론: ADR-013의 대안대로 E3 정렬 테이블은 DuckDB에서 정렬한 뒤 PyIceberg로 쓴다. E3는 2차 범위다.

### #10·#11 상세 (EC2 m7i.xlarge, Amazon Linux 2023, 2026-11-22)

`infra/terraform/spike`에 `create_ec2=true`로 띄웠다. 계정에 기본 VPC가 없어 `network.tf`로 전용 VPC를 추가했다. 스크립트: `bench/spike/ec2/`.

| 항목 | 결과 |
|---|---|
| 환경 | Python 3.12.16, DuckDB 1.5.5, PostgreSQL 16.16 (기본 설정: shared_buffers 128MB, work_mem 4MB) |
| S 크기표 재측정 | 3,927,554행 (노트북과 같음 → S3 데이터 = 원본), silver 78.2MB, bronze 347.8MB |
| PG 적재 | Parquet→CSV 0.7초(377MB), COPY 4.8초, VACUUM ANALYZE 0.4초, 힙 444MB |
| PG 인덱스 | BRIN(created_at) 0.4초·32kB, B-tree(repo_id) 1.1초·37MB |
| DuckDB 콜드/웜 | 0.151\~0.157초 / 0.073\~0.074초 |
| PG 테이블 전체 읽기 콜드/웜 | read 56,848·2.06\~2.30초 / read 약 56,800·0.34초 (링 버퍼 → 웜 효과는 OS 캐시) |
| PG 인덱스만 읽기 콜드/웜 | read 4,759 / read 0 |
| 디스크 (dd direct I/O 2GB) | 133MB/s (gp3 125MiB/s와 일치) |

- `count(distinct)`가 work_mem 4MB를 넘어 임시 파일 약 90MB를 썼다 → PG 설정을 기본값으로 둘지 결정 필요 (4단계 전).
- 추정: M 적재 약 35초·힙 약 3GB, L 약 2.5분·힙 약 13GB. 50GB 디스크로 충분하다.

### #10 상세

작업 공간(2 vCPU, 7GB RAM) PostgreSQL 16.15. 노트북 수치는 따로 잰다.

| 단계 | 결과 |
|---|---|
| 방법 | DuckDB로 silver 7개 칸을 CSV로 내보냄 → `\copy ... (format csv, header)` |
| XS (1시간, 158,388행) COPY | 0.20초 |
| BRIN(`created_at`) 생성 | 0.02초, 24kB |
| B-tree(`repo_id`) 생성 | 0.05초, 2.5MB |
| 힙 크기 | 19MB (같은 데이터 Parquet zstd 4.5MB의 약 4배) |

PG 적재는 병목이 아닐 가능성이 높다. L 규모에서도 단순 비례 계산으로 수 분 수준 (추정).

## 2. 크기 측정 (샘플 1시간 기준)

| 형태 | 크기 |
|---|---|
| 원본 json.gz | 21.83MB |
| bronze (Parquet zstd, payload JSON 문자열) | 17.54MB |
| silver_events (Parquet zstd, 7칸) | 4.47MB |

이벤트 타입 분포 (같은 시간): PushEvent 84%, CreateEvent 10%, DeleteEvent 4%, 나머지 2% 미만.

**silver 크기 추정 (추정, 10월 실측 아님):**
- 2026년 6월 수준(시간당 약 16만 건)이면 L(30일) ≈ 4.47MB × 720 ≈ **3.2GB**.
- 2026년 10월 보고 수준(1\~25일 시간당 5\~9만 건, 이후 약 3천 건)이면 L ≈ **1GB 안팎**.
- 둘 다 §5 "너무 작음" 기준에 걸릴 가능성이 높다. 기간 결정(0-1) 뒤에 대안(bronze 규모 실험 / 기간 확장 / 스캔량 중심)을 고른다.

## 2-1. 2026년 8월 시간별 gz 크기 (실측, 2026-11-22)

`ingestion/check_hour_sizes.py 2026-08` 결과. 744개 파일 모두 존재 (HTTP 206), 합계 11.65GB.

- 시간당 중앙값 18.9MB (1\~16일만 보면 20.7MB).
- "작은 시간" 기준: 그달 중앙값의 절반 미만. 175개 시간이 해당.
- **1\~16일은 대체로 정상.** 일 합계 370\~534MB. 06일 14·16시, 07일 9\~13시만 작음.
- **17일부터 불안정.** 18\~21일 크게 줄어듦 (20일 91.5MB), 22\~24일 회복, 25\~31일 다시 줄어듦 (28\~30일 약 170\~190MB).
- 작은 시간이 하나도 없는 날: 01\~05, 08\~16, 23, 24, 26일. **가장 긴 연속 구간은 08\~16일 (9일).**
- 결론: 8월 안에서는 M(7일)·S·XS는 고를 수 있지만, **끊김 없는 L(30일)은 없다.** → 7월 확인 후 고정 기간을 7월로 변경 (§2-2, ADR-016).

## 2-2. 2026년 7월 시간별 gz 크기 (실측, 2026-11-22)

`ingestion/check_hour_sizes.py 2026-07` 결과. 744개 파일 모두 존재 (HTTP 206).

- 시간당 중앙값 21.0MB. 일 합계 481.2(16일) \~ 570.9MB(4일), 합계 약 15.8GB.
- 그달 중앙값의 절반 미만인 시간: **07-16 22시, 23시 두 개뿐.**
- 결정 (ADR-016): XS = 07-22 14시, S = 07-22 (498.7MB), M = 07-20\~26 (약 3.5GB), L = 07-01\~30.
- silver 추정 (gz 대비 약 20%, 6월 샘플 비율): L 약 3GB, M 약 0.7GB.

## 2-3. S 규모 (2026-07-22) 크기표 (실측, 2026-11-22)

`bench/spike/measure_day.py data/raw/2026-07-22-*.json.gz` 결과. 측정 환경: 노트북의 Claude 작업용 VM (DuckDB 1.5.5, 2코어, 메모리 제한 2GB). 시간 칸은 이 VM 기준이라 벤치마크 수치로 쓰지 않는다.

| 테이블 | 행 수 | Parquet (zstd) | 비고 |
|---|---|---|---|
| 원본 json.gz (24개) | — | 498.7MB (gz) | |
| bronze_events | 3,927,554 | 348.0MB | payload JSON 문자열 포함 |
| silver_events | 3,927,554 | 78.5MB | 7칸. event_id 중복 없음 |
| silver_pr_labels | 4,542 | 0.1MB | labeled 이벤트의 라벨 펼침 |

이벤트 타입 분포: PushEvent 3,679,042 (**93.7%**), CreateEvent 161,024 (4.1%), DeleteEvent 70,317 (1.8%), PullRequestEvent 6,545, IssueCommentEvent 3,085, IssuesEvent 2,260, PullRequestReviewEvent 1,517, PullRequestReviewCommentEvent 1,360, **WatchEvent 1,347**, ReleaseEvent 509, ForkEvent 340, 나머지 200 미만.

**규모별 추정 (S × 일수, 추정):**

| 규모 | silver_events | bronze_events |
|---|---|---|
| M (7일) | 약 550MB | 약 2.4GB |
| L (30일) | 약 2.4GB | 약 10.4GB |

### 발견 1: silver는 "너무 작음" 기준의 절반을 이미 충족 → ②까지 확인, **너무 작지 않음** (아래 "silver 기준 ②")
- 기준 (§5): ① silver L이 노트북 메모리보다 훨씬 작고 ② M에서 엔진 간 시간 차이가 측정 오차 수준.
- ①은 충족: silver L 약 2.4GB, 노트북 RAM 16GB.
- ②는 엔진을 실제로 돌려 봐야 안다. 4단계 하네스 이전에 DuckDB로 M 규모 Q1\~Q3를 간단히 돌려 확인하는 것을 제안.
- bronze L은 약 10GB라 규모 실험 대안 ①(bronze로 규모 실험)은 의미 있는 크기다.

### 발견 2: 이벤트 구성이 크게 치우침 → Q1 의미 약화 (결정됨: ADR-021, 순위 = 7일 고유 기여자 합)
- 2026년 7월은 파일 크기로는 완전하지만, PushEvent가 93.7%이고 WatchEvent(별)는 하루 1,347건뿐이다. 상류 Events API 변경과 수집 감소의 영향으로 보인다 (issue #326 보고자의 "2026년 봄 non-push 이벤트 붕괴"와 일치, 확인된 원인은 아님).
- Q1(trending_repos)은 7일 이동 별 수(`rolling_7d_stars`)로 순위를 매긴다. 별이 하루 1,347건이면 Top 100은 동점이 많아 대시보드 지표로서 의미가 약하다.
- 벤치마크 관점에서는 문제가 작다: Q1의 비용은 전체 이벤트를 저장소·날짜로 집계하는 부분에서 나오고, 그 부분은 그대로다.
- Q4도 라벨 행이 하루 4,542건으로 작다. 다만 E5의 비용은 bronze 전체에서 PR 이벤트를 골라 JSON을 파싱하는 데서 나오므로 실험은 성립한다.
- 선택지: (a) 그대로 두고 README에 데이터 성질로 적기 (b) Q1 순위 기준을 별 → 전체 이벤트 수나 고유 기여자 수로 바꾸기 (ADR 필요). 4단계 SQL 동결 전까지 정하면 된다.

## 2-3b. M 규모 (2026-07-20\~26) 크기표와 silver 기준 ② (EC2, 2026-11-28)

도구: `bench/spike/ec2/m_check.sh` (raw 168개 → `measure_day.py` → `pg_load.sh` → `m_queries.py`). 환경: EC2 m7i.xlarge, gp3 50GB(3,000 IOPS, 125MiB/s), DuckDB 1.5.5, PostgreSQL 16.16 기본 설정. 스파이크 확인이라 `bench/results/`에 남기지 않는다.

| 테이블 | 행 수 | 크기 | 만드는 시간 |
|---|---|---|---|
| 원본 json.gz (168개) | — | 3,497.8MB (gz) | — |
| bronze_events | 27,849,201 | 2,430.7MB (Parquet zstd) | 48.5초 |
| silver_events | 27,849,201 | **544.6MB** (Parquet zstd) | 36.3초 |
| silver_pr_labels | 29,638 | 0.6MB | 23.4초 |
| PostgreSQL 힙 | 27,849,201 | 3,132MB (BRIN 120kB, B-tree 234MB) | COPY 53.7초, VACUUM ANALYZE 9.9초, BRIN 3.0초, B-tree 14.1초 |

- 고유 event_id 27,849,189 = 행 수보다 12개 적다. 날짜 경계에서 같은 이벤트가 두 번 들어온 것으로 보인다 (S 하루치는 중복 없음). **3단계 silver 증분에서 event_id 중복 제거가 필요하다.**
- 추정(S × 7)과 비교: silver 550MB 추정 → 544.6MB 실측, bronze 2.4GB 추정 → 2,430.7MB 실측.

### silver 기준 ② (설계 §5, ADR-015 §5)

임시 Q1\~Q3(`bench/spike/sql/m_check/`, v1 마트 로직, 결과는 요약값 한 행, 4단계 동결 전)를 DuckDB(Parquet)와 PostgreSQL(힙)로 콜드 3회·웜 3회 실행. 콜드는 `bench/CACHES.md` 방법(OS 캐시 비우기, PG 재시작, DuckDB 새 프로세스).

| 쿼리 | DuckDB 콜드 / 웜 (중앙값) | PostgreSQL 콜드 / 웜 (중앙값) | 웜 기준 차이 | 결과 일치 |
|---|---|---|---|---|
| Q1 trending | 3.237초 / 2.943초 | 240.601초 / 61.308초 | 약 21배 | 같음 (`1497\|6457\|13563\|3901`) |
| Q2 retention | 1.884초 / 1.588초 | 30.955초 / 9.779초 | 약 6배 | 같음 |
| Q3 categories | 3.011초 / 2.699초 | 44.610초 / 30.486초 | 약 11배 | 같음 |

- 반복 간 흔들림: 모든 칸에서 최소·최대가 중앙값의 ±2% 안.
- **판단: 너무 작지 않음.** 엔진 간 차이가 6\~21배(콜드 최대 74배)로 측정 오차보다 훨씬 크다. 대안(bronze 규모 실험, 기간 확장, 스캔량 중심)은 쓰지 않는다.
- 차이의 방향은 이 프로젝트가 설명하려는 저장 구조와 맞는다: DuckDB는 컬럼 저장 544.6MB에서 필요한 칸만, PostgreSQL은 행 저장 힙 3,132MB 전체를 읽는다.
- **남은 의문 (4단계 전, "PG 설정" 결정과 연결):** PG Q1 콜드 240.6초는 웜 61.3초보다 약 179초 길다. 힙 3.1GB를 125MiB/s로 읽는 데는 약 25초면 충분해서 읽기만으로 설명되지 않는다. 기본 `work_mem` 4MB라 정렬·집계가 임시 파일로 넘치는 영향으로 보인다 (원인은 추정, `EXPLAIN (ANALYZE, BUFFERS)`의 temp 읽기·쓰기로 확인 필요). PG를 기본 설정으로 잴지 튜닝할지가 엔진 비교 수치를 크게 바꾼다.

## 2-4. 노트북 사양 (벤치마크 환경 후보)

- Intel Core Ultra 5 125H (기본 3.6GHz), RAM 16GB (사용 가능 15.6GB), SSD 477GB (여유 약 116GB), Windows 64비트.
- 저장소 작업은 Windows PowerShell에서 직접 실행 중.

## 3. 남은 일 (2026-11-28 갱신)

완료: 체크리스트 #1\~8, #10\~12, 7월 크기표, `bench/CACHES.md`, ADR-003(MWAA + 사설 VPC + NAT 인스턴스 승인), ADR-007(파티션 교체, 스파이크 결과), ADR-013(E3 = DuckDB 정렬 → PyIceberg). #9 Glue 연동은 선택 항목이라 건너뛴다.

1. ~~silver "너무 작음" 기준 ②~~ → 너무 작지 않음 (§2-3b, ADR-015 §5)
2. 스파이크 EC2 `terraform destroy` → **1단계 완료 (2026-11-28)**

결정 대기 (4단계 SQL 동결 전까지): ~~Q1 순위 기준~~ (결정됨, ADR-021), **PG 설정(기본값 vs 튜닝)** — M 규모에서 PG Q1 콜드가 웜보다 약 179초 길어 영향이 크다 (§2-3b).
