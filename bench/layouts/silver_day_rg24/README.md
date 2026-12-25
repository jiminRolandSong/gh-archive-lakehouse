# 레이아웃 `silver_day_rg24`·`silver_day_sorted`: 행 그룹 통제(E2)와 정렬(E3) (ADR-033)

`silver_day`와 같은 행·칸·파티션(`day(created_at)`)의 `silver_events`를 DuckDB로 읽어 PyIceberg로 쓴 테이블 두 개다.
같은 스크립트(`bench/write_pyiceberg_tables.py`)와 같은 설정으로 만들고, 다른 것은 행 순서뿐이다.

| 레이아웃 | 행 순서 | 재는 쿼리 | 비교 |
|---|---|---|---|
| `silver_day_rg24` | `silver_day` 그대로 | Q1\~Q3, Q6 | E2: `silver_day`(행 그룹 1개), `silver_hourly`(파일 24개)와. E3: 정렬 없는 쪽 기준 |
| `silver_day_sorted` | 하루 안에서 `repo_id` 정렬 | Q6 | E3: `silver_day_rg24`와 |

- 하루 = 파일 1개, 행 그룹 23\~24개 (행 그룹마다 최대 169,500행, zstd).
- `silver_day`와는 Parquet을 쓴 프로그램도 다르다. 칸별 크기와 인코딩을 `inspect_files.py`로 비교해 결과에 적는다 (ADR-033 결정 4).
- 규모 XS·S·M. XS는 하루의 1시간뿐이라 행 그룹이 1개다 (노트북 기능 확인용).
- 데이터 위치: `s3://<LAKE_BUCKET>/bench/<레이아웃>_<규모>/silver_events/`

## 만드는 순서 (노트북, 사람이 한 번 실행)
1. `terraform -chdir=infra/terraform/main apply`로 Glue 데이터베이스 6개를 만든다.
2. `pip install -r requirements-write.txt`
3. 규모마다 (`xs`, `s`, `m`):
   ```powershell
   python bench/fetch_tables.py --layout silver_day --scale s
   python bench/write_pyiceberg_tables.py --layouts silver_day_rg24 silver_day_sorted --scale s --allow-cloud
   ```
4. 스크립트가 출력한 "완료" 줄로 아래 표를 채운다.

비용(추정): Athena는 쓰지 않는다. M 사본을 노트북으로 받는 전송 요금이 약 $0.08 (0.8GB × $0.09)이고, S3 저장은 두 테이블 합쳐 한 달 $0.05 안쪽이다.
M은 원래 EC2에서만 받지만, 테이블을 만드는 이번 한 번만 노트북에서 받는다 (측정용 EC2 역할에는 lake 버킷 `bench/`와 Glue 쓰기 권한이 없다).

### 중간에 실패하면
테이블은 마지막에 한 번에 생기므로 Glue에는 아무것도 없다. S3 위치에 남은 파일을 확인하고 비운 뒤 다시 실행한다.
"완료" 앞에서 "기대와 다르다"로 멈췄다면 테이블은 이미 있다. 측정에 쓰지 말고 원인을 본다.

## 규칙
- 만든 뒤에는 INSERT·DELETE·OPTIMIZE·VACUUM을 하지 않는다 (ADR-029).

## 만든 기록
| 만든 날 (UTC) | 레이아웃 | 규모 | 행 수 | 데이터 파일 | 행 그룹 (날별) | 크기 합 (바이트) | 마지막 스냅샷 ID |
|---|---|---|---|---|---|---|---|
| 2026-12-25 | `silver_day_rg24` | XS | 165,773 | 1 | 1 | 3,646,808 | `3394013814832842878` |
| 2026-12-25 | `silver_day_sorted` | XS | 165,773 | 1 | 1 | 2,759,539 | `7467228596997991458` |
| 2026-12-25 | `silver_day_rg24` | S | 3,927,554 | 1 | 24 | 112,270,059 | `8291627285951798516` |
| 2026-12-25 | `silver_day_sorted` | S | 3,927,554 | 1 | 24 | 60,033,073 | `2926886542284038351` |
| 2026-12-25 | `silver_day_rg24` | M | 27,849,189 | 7 | 24, 24, 24, 23, 24, 24, 24 | 765,680,307 | `4001847055640721682` |
| 2026-12-25 | `silver_day_sorted` | M | 27,849,189 | 7 | 24, 24, 24, 23, 24, 24, 24 | 414,846,581 | `9211852297094144368` |

- 행 수는 모든 규모에서 `silver_day`와 같다. 노트북 DuckDB로 XS·S의 결과 해시도 같은 것을 확인했다 (`rg24` Q1\~Q3·Q6, `sorted` Q6). M의 답은 EC2 회차에서 확인한다.
- S `rg24`는 모든 행 그룹의 `repo_id` 범위가 거의 전체이고, `sorted`는 범위가 차례로 이어진다.
- **정렬한 쪽이 크기도 작다** (S·M 모두 `rg24`의 약 54%). E3의 차이에는 행 그룹 건너뛰기와 크기 감소가 함께 들어 있다.
