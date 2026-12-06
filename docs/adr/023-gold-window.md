# ADR-023: gold 마트 = 최근 90일, v1 마트를 Athena로 옮기는 규칙

한국어 · [English](023-gold-window.en.md)

- 상태: 승인 (2026-11-28)
- 관련: ADR-004 (계층), ADR-016 (Q4·label_usage 정의), ADR-021 (Q1 순위), ADR-022 (증분)
- 구현: phase 3 PR 4 (`models/intermediate/`, `models/marts/`)

## 배경
- 레이크에는 2026년 7월 전체(벤치마크 고정 기간)와 2026-11-28부터의 데이터만 있다. 8~11월은 원본이 불안정해 채우지 않았다 (issue #326).
- v1 마트는 "행 7개" 이동합(`rows between 6 preceding`)과 `lag(event_count, 7)`을 쓴다. 전체 기간으로 계산하면 7월 31일 다음 행이 11월 28일이 되어, 11월 초 일주일의 숫자에 7월 값이 섞인다.

## 결정 1: gold는 가장 최근 데이터 날짜를 포함한 90일만 계산한다
- `int_gold_window`가 silver_events의 최대 `created_at` 날짜에서 `gold_window_days - 1`일을 뺀 시작 시각을 낸다 (기본 90, `dbt_project.yml` vars).
- 마트는 silver를 직접 읽지 않고 `int_gold_events`, `int_pr_labels`(기간 안의 silver)를 거친다.
- 기준이 실행 날짜가 아니라 **데이터 날짜**다. 데이터가 7월뿐이면 7월로 계산하고, 11월 데이터가 들어오면 7월이 자연히 빠진다.
- gold는 매일 전체를 다시 만든다(`table`). 읽는 양이 90일로 묶여 매일 스캔이 늘지 않는다.

### 검토한 선택지
| 안 | 탈락 이유 |
|---|---|
| 달력 기준 창으로 전체 기간 계산 | 이동합을 자기 조인 등으로 다시 써야 해서 v1 로직과 멀어지고, 매일 전체 silver를 읽어 스캔이 계속 는다 |
| v1 그대로 (행 기준, 전체 기간) | 11월 초 일주일의 이동합·7일 전 비교가 7월 값과 섞인다 |

### 대가
- 대시보드에서 7월이 사라진다 (벤치마크는 silver를 직접 쓰므로 영향 없음).
- `mart_contributor_retention`의 코호트는 "gold 기간 안에서 처음 보인 달"이다. v1도 "적재된 데이터 안에서 처음 보인 달"이었으므로 성질은 같다.
- 90일 안에서도 빠진 날이 있으면 v1과 같이 행 기준 창이 그 날을 건너뛴다.

## 결정 2: v1 마트를 Athena(Trino)로 옮기는 규칙
- 로직은 v1 그대로 두고 문법만 바꾼다. 바꾼 곳:
  - `datediff('month', a, b)` → `date_diff('month', a, b)`
  - `date_trunc('day', created_at)` → `cast(created_at as date)` (날짜 칸을 date 타입으로)
  - `qualify` 없음 → 순위 하위 쿼리 + `where`
  - `lateral flatten` → 필요 없음 (silver_pr_labels가 이미 펼쳤다)
  - 정수 나눗셈: Trino는 정수끼리 나누면 몫만 남는다. `safe_divide`가 분자를 double로 바꾼다 (retention_rate, wow_growth_rate, code_contribution_ratio가 v1처럼 소수가 된다)
  - 여러 칸 `count(distinct a, b)` 없음 → 두 값을 이은 문자열로 센다 (`mart_label_usage`)
  - 마트 끝의 `order by` 제거 (테이블로 저장할 때 의미 없음. 정렬은 읽는 쪽에서)
- 정의 변경은 앞선 ADR 그대로:
  - `mart_trending_repos`: 순위 = `rolling_7d_contributors` (ADR-021). 칸 추가.
  - `mart_label_usage`: 순위·값 = 라벨이 붙은 PR 수 `labeled_pr_count` (ADR-016). v1의 `label_applied_count`, `unique_prs`는 뺐다.
- `stg_gh_events`(v1 staging)는 지웠다. 파싱·중복 제거는 silver가 한다.
- intermediate는 v1처럼 ephemeral이라 dbt 테스트를 걸 수 없다. v1의 surrogate key 칸과 그 유일성 테스트는 빼고, 마트에 칸 조합 유일성 테스트(`dbt_utils.unique_combination_of_columns`)를 건다.

## 영향
- Streamlit(3단계 6번)은 칸 이름이 바뀐 곳을 따라 고쳐야 한다: 트렌딩 순위 기준과 라벨 화면(`label_applied_count` → `labeled_pr_count`). 지표 의미가 바뀐 것이고 기능 추가가 아니다 (ADR-016·021).
- 인사이트(`insights/`)도 같은 칸을 읽으므로 5번에서 함께 고친다.
