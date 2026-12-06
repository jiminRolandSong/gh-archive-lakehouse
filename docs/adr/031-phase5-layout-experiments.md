# ADR-031: 5단계 레이아웃 실험의 변형 테이블, E5 쿼리 위치, DuckDB 스캔 근거

한국어 · [English](031-phase5-layout-experiments.en.md)

- 상태: 승인 (2026-12-06)
- 관련: ADR-013 (실험 E1~E5), ADR-029 (규모별 고정 테이블), ADR-030 (측정 오차 안의 차이), ADR-011·017 (데이터 위치·EC2), ADR-004 (bronze)

## 배경
- ADR-013은 무엇을 비교할지(E1~E5)를 정했고, ADR-029는 "레이아웃 추가 = `bench_layouts` + `bench/layouts/<레이아웃>/` CTAS SQL"이라는 틀을 정했다.
  변형 테이블을 실제로 어떻게 만들지, E5의 bronze 쿼리를 어디에 둘지(v1은 동결), E1·E2 원인 분석의 근거(DuckDB가 읽은 파일 수·바이트)를 어떻게 남길지는 정하지 않았다.
- 1차 범위: E1·E2·E4·E5 × DuckDB, E1·E4 × Athena, 규모 S·M (ADR-015). E3(정렬)와 L은 2차.

## 결정 1: 변형 테이블은 고정 테이블(`silver_day`)에서 복사한다

| 레이아웃 ID | 실험 | 만드는 방법 | 원본 | 담는 테이블 |
|---|---|---|---|---|
| `silver_day` (기존) | 모든 실험의 기준 | ADR-029 | 운영 silver | `silver_events`, `silver_pr_labels` |
| `silver_nopart` | E1 | 파티션만 빼고 CTAS. 파일 수·크기는 Athena가 쓰는 대로 두고 `$files`로 기록 | `gh_archive_bench_silver_day_<규모>` | `silver_events` |
| `silver_hourly` | E2 | `day(created_at)` 파티션으로 빈 테이블을 만들고, **1시간 구간씩 INSERT** (S = 24회, M = 168회) | `gh_archive_bench_silver_day_<규모>` | `silver_events` |
| `bronze_day` | E5 | `day(created_at)` 파티션 CTAS, 칸은 운영 bronze와 같음 (payload JSON 문자열) | 운영 `gh_archive_bronze.bronze_events` | `bronze_events` |

- **원본을 운영 silver가 아니라 `silver_day`로 하는 이유**: 비교하는 두 테이블의 행이 같다는 것이 만드는 방법에서 보장된다. 운영 silver는 매일 바뀌고 VACUUM된다.
  bronze는 고정 사본이 없어서 운영 bronze에서 가져온다. 행 수는 bronze_day가 silver_day보다 조금 많다 (중복 제거는 silver에서 하므로. 스파이크 M: 27,849,201 vs 27,849,189). 결과 비교는 행 수가 아니라 Q4 결과 해시로 한다 (결정 2).
- **E2를 시간마다 INSERT로 만드는 이유**: 매시 들어오는 데이터를 그때그때 쓰고 컴팩션하기 전의 모양을 그대로 흉내 낸다. 기본 파이프라인은 하루 파티션을 한 번에 교체해서 작은 파일이 생기지 않는다 (ADR-013 E2 주의점).
  Athena가 INSERT 한 번에 파일을 여러 개 쓸 수 있으므로 실제 파일 수는 `$files`로 세서 기록한다. 168번의 INSERT는 콘솔 대신 스크립트로 실행한다 (`--allow-cloud` 필수, 사람이 실행). SQL은 `.sql` 파일에 두고 시간 구간은 Athena 실행 파라미터로 넘긴다 (문자열 조합 금지, CLAUDE.md §4).
  INSERT마다 스냅샷이 하나씩 생기므로 "만든 기록"에는 마지막 스냅샷 ID를 적는다. 이 테이블에 OPTIMIZE·VACUUM을 하지 않는다 (작은 파일이 실험 대상이다).
- **E1의 파일 수를 맞추지 않는 이유**: Athena로 파일 수를 정확히 맞추기 어렵고 절차가 복잡해진다. 대신 파일 수·크기를 기록해 원인 분석에 쓴다.
  예상해 둘 것: 데이터가 날짜 순서로 쌓여 있으면 파티션이 없어도 DuckDB가 Parquet 행 그룹의 min/max로 일부를 건너뛸 수 있다. 그렇게 나오면 숨기지 않고 "파티션 대신 파일 안 통계가 한 일"로 보고한다.
- **E4는 새 테이블이 없다**: `silver_day`에서 Q7a(`SELECT *` 쪽)와 Q7b(두 칸)를 비교한다. 같은 회차에서 잰 값끼리 비교한다.
- 변형 테이블에는 그 실험의 쿼리가 읽는 테이블만 만든다 (E1 Q5, E2 Q1~Q3은 `silver_events`만, E5 Q4 bronze는 `bronze_events`만). 실행기는 레이아웃마다 읽을 테이블과 쿼리를 안다.
- Glue 데이터베이스 이름 규칙(`gh_archive_bench_<레이아웃>_<규모>`)과 "만든 뒤 변경 금지"는 ADR-029 그대로다. 규모는 XS(노트북 개발용)·S·M.
- 비용(추정): `silver_hourly` M은 INSERT 168회가 각각 하루 파티션(약 113MB)을 읽을 수 있어 최대 약 19GB ≈ $0.10. `bronze_day` M은 bronze 7일(약 2.4GB) 한 번 ≈ $0.012. 나머지는 1센트 미만. workgroup 쿼리당 스캔 상한(10GB)에 걸리지 않는다.

## 결정 2: E5 bronze 쿼리는 `bench/queries/e5/`에 두고 함께 동결한다
- 파일: `bench/queries/e5/duckdb/q4_label_usage.sql`. v1 Q4와 같은 질문(라벨별 라벨이 붙은 PR 수 일별 Top 20, ADR-016)을 `bronze_events`의 payload JSON을 파싱해서 답한다.
  - 2026-12-06 보완 (5단계 PR 3): 처음에는 파일 이름을 `q4_label_usage_bronze.sql`로 적었으나, 쿼리 이름을 v1과 같게 두고 폴더(쿼리 세트 `e5`)로 구분하기로 했다. 결과 행의 `query`가 `q4_label_usage`로 같아서 `check_consistency.py`가 silver Q4와 bronze Q4의 해시를 고치지 않고 비교한다. 결과 행의 `query_set`(v1 / e5)과 `layout_id`로 둘을 구분한다. 레이아웃별 쿼리 세트는 `bench/engines/common.py`의 `LAYOUTS`.
- v1은 건드리지 않는다. 새 파일의 해시도 동결 목록에 넣어 테스트가 지킨다. v2를 만들지 않는 이유: v1 전체를 복사하면 같은 쿼리의 사본이 생기고 엔진 비교 결과와 쿼리 버전이 갈린다.
- **정합성**: 같은 규모에서 bronze Q4와 silver Q4(v1)의 결과 해시가 같아야 E5 측정이 유효하다. 다르면 무효로 표시하고 원인을 조사한다 (CLAUDE.md §5-7).
- E5는 DuckDB 로컬 사본으로만 잰다. Athena로 bronze를 벤치마크하지 않는다 (CLAUDE.md §6, ADR-004).

## 결정 3: DuckDB가 읽은 파일 수·바이트는 측정과 따로 한 번 기록한다
- E1·E2의 원인 근거로 "몇 개 파일·몇 바이트를 읽었나"가 필요하다. Athena는 결과 행에 스캔 바이트가 이미 있다.
- DuckDB는 시간 측정이 끝난 뒤, 같은 테이블·쿼리마다 **따로 1회** 프로파일링(EXPLAIN ANALYZE 또는 프로파일 출력)을 실행해 결과를 `bench/results/explain_duckdb_<시각>.jsonl`로 남긴다. 측정 회차의 시간에는 영향을 주지 않는다.
- DuckDB 1.5의 iceberg 읽기가 프로파일에 어떤 항목(읽은 파일 수, 건너뛴 파일, 읽은 바이트)을 내는지는 구현 PR에서 확인하고, 실제 확인한 항목만 기록한다. 바이트가 나오지 않으면 Iceberg 매니페스트로 "쿼리 조건에 맞는 파일 목록과 크기"를 계산해 대신 적고, 그 사실을 결과에 표시한다.

## 결정 4: 결과 판정
- 두 레이아웃의 중앙값 차이가 재현성 임계값 안이면 "차이 없음"으로 쓴다 (ADR-030 결정 2).
- S에서 E1은 건너뛸 파티션이 없어 "차이 없음"이 기준선이다 (ADR-029 결정 4). 차이는 M에서 본다.
- 예상과 다른 결과는 별도 섹션에 숨기지 않고 정리한다 (설계 §5단계).

## 감수하는 것
- E1에서 파일 수가 두 테이블 사이에 다르면 "파티션"과 "파일 수" 효과가 섞인다. 파일 수·크기 기록과 결정 3의 근거로 나눠 설명한다.
- `silver_hourly`는 INSERT 168회라 만드는 데 시간이 걸린다 (회당 수 초~수십 초, 스크립트로 자동 실행).
- bronze_day는 silver_day와 원본이 달라 행 수가 조금 다르다. 같은 답(해시)으로 검증한다.
