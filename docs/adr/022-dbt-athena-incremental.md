# ADR-022: dbt-athena 증분 구현 (날짜 범위 교체), raw 외부 테이블, silver_pr_labels 파티션

한국어 · [English](022-dbt-athena-incremental.en.md)

- 상태: 승인 (2026-11-28)
- 구체화하는 ADR: ADR-007 §2 (증분 = 하루 파티션 교체, 구현 방법은 3단계에서 확인), ADR-004 (계층), ADR-006 (스키마, silver_pr_labels 파티션 미정)
- 구현: phase 3 PR 3 (`macros/run_days.sql`, `models/bronze/`, `models/silver/`, `infra/terraform/main/raw_table.tf`)

## 결정 1: 증분 = 날짜 범위를 지우고 다시 넣기 (append + pre_hook DELETE)
- bronze_events, silver_events, silver_pr_labels는 `incremental` + `incremental_strategy='append'`이다.
- 처리할 날짜(UTC)는 dbt 변수 `start_day`·`end_day`로 받는다(둘 다 포함). 없으면 **어제 하루**다. 매일 작업과 백필이 같은 코드다.
- `pre_hook`이 대상 테이블에서 그 범위를 `DELETE`하고, 모델이 그 범위의 행만 만들어 붙인다. 같은 범위를 다시 돌려도 중복이 없다 (멱등).
- 날짜 파티션을 통째로 지우므로 Athena가 삭제 파일 없이 처리한다 (스파이크 #6). 검증 기준은 ADR-007 그대로 `$snapshots` summary의 `total-delete-files` = 0.
- 첫 실행(테이블 없음)에서는 DELETE가 빈 문자열이 되어 dbt가 건너뛰고, 그 범위로 테이블을 만든다.
- **`full_refresh=false`**: `--full-refresh`를 줘도 이 세 모델은 다시 만들지 않는다. 다시 만들면 이번 범위만 남고 나머지 날짜가 사라진다.
- DELETE 뒤 INSERT가 실패하면 그 범위가 빈 채로 남는다. 같은 범위를 다시 돌리면 채워진다 (재시도·알림은 3단계 5번 매일 작업에서).

### 검토한 선택지
| 안 | 탈락 이유 |
|---|---|
| dbt-athena `merge` (unique_key = event_id) | merge-on-read라 실행마다 위치 삭제 파일이 생기고, Athena로는 지울 수 없다 (ADR-007 §2) |
| dbt-athena `microbatch` | Iceberg에서는 내부적으로 MERGE를 쓴다 (dbt-athena 1.11.2 `incremental.sql` 확인). 위와 같은 이유 |
| `insert_overwrite` | dbt-athena에서 Hive 테이블 전용이다 |
| 매일 전체 다시 만들기 (`table`) | bronze는 raw 전체를 매일 다시 읽어야 한다. 스캔이 날마다 늘고 쿼리당 상한(10GB)을 곧 넘는다 |

## 결정 2: 다음 날 0~2시 파일까지 읽는다 (늦게 실린 이벤트)
- bronze는 처리 날짜의 시간 파일 전부와 **다음 날 0시~`late_hours`(기본 2)시 파일**을 읽고, `created_at`이 처리 범위 안인 행만 남긴다.
- 근거: 같은 이벤트가 이웃한 두 시간 파일에 들어 있는 경우가 있다 (7월 M에서 날짜 경계 중복 12건). 파일 시간과 이벤트 시간이 어긋날 수 있으므로, 날짜는 파일 경로가 아니라 `created_at`으로 정한다.
- 대가: 매일 작업은 다음 날 2시 파일이 올라온 뒤(02:15 UTC 수집 이후)에 돌아야 한다. 3단계 5번에서 일정을 그에 맞춘다.
- raw 파티션 조건은 날짜를 하나씩 나열한 등호 조건으로 만든다. 파티션 프로젝션이 해당 경로만 읽는다.

## 결정 3: raw 외부 테이블 = Terraform (`aws_glue_catalog_table`)
- `gh_archive_raw.raw_events`를 Terraform으로 만든다. Glue DB를 이미 Terraform이 관리하고, 리소스는 Terraform으로만 만든다(CLAUDE.md §6).
- 파티션 프로젝션(year/month/day/hour, 두 자리)이라 새 파일이 올라와도 등록할 필요가 없다.
- actor·repo·payload·created_at을 문자열로 선언한다. OpenX JSON SerDe가 객체를 원본 JSON 문자열로 돌려준다. bronze는 원본을 그대로 보존하고(ADR-004), silver가 필요한 칸만 꺼낸다.
- 탈락: dbt `run-operation`으로 `CREATE EXTERNAL TABLE` (Terraform 밖 리소스가 생긴다).

## 결정 4: silver_pr_labels = day(created_at) 파티션 (ADR-006 §3 미정 해소)
- silver_events와 같은 `day(created_at)` 파티션을 둔다.
- 근거: 결정 1의 "날짜 범위 지우기"가 삭제 파일 없이 처리되려면 날짜 파티션이 필요하다. 파티션이 없으면 매일 DELETE가 삭제 파일을 남기거나, 매일 전체를 다시 만들어야 한다(bronze payload 전체 스캔이 날마다 늘어난다).
- 대가: 하루 파일이 수십 KB로 작다. 테이블 전체가 M 기준 0.6MB라 성능 영향은 없다. 원래 제안("없음, 작아서")은 크기만 본 것이었다.

## 그 밖의 구현 규칙
- 흐름은 raw → bronze → silver다. silver 두 테이블은 bronze에서 만든다.
- event_id 중복 제거는 silver에서 한다 (event_id마다 `created_at`이 가장 이른 행 하나). Snowflake 기준값(`bench/layouts/snowflake_native/02_silver_tables.sql`)과 같은 규칙이다. bronze는 원본 그대로 둔다.
- 모든 테이블은 Iceberg + Parquet(zstd). 위치는 `s3_data_naming: schema_table_unique`.
- v1(Snowflake) 모델(staging, intermediate, marts)과 v1 원천은 `dbt_project.yml`에서 꺼 둔다. phase 3 PR 4에서 gold로 다시 쓴다.
- SQL 검사: sqlfluff(athena 방언, jinja 템플레이터 + dbt 기본 함수). `macros/run_days.sql`은 dbt 전용 객체를 써서 검사 때 대역 매크로로 바꾼다 (`.sqlfluff`). CI는 `dbt parse`도 돌린다 (접속 없음).
- 백필: 쿼리당 스캔 상한이 10GB라 7월 raw 전체(약 15GB gz)는 한 번에 안 된다. 일주일씩 나눠 돌린다.
