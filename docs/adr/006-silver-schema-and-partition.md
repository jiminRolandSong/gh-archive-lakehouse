# ADR-006: silver 스키마, PR 라벨 테이블, 파티션 키

한국어 · [English](006-silver-schema-and-partition.en.md)

- 상태: 승인 (2026-11-16)
- ADR-004(계층)와 ADR-005(쿼리 출처)를 구체화한다.

## 1. PR 라벨 = 라벨 전용 silver 테이블
- 라벨 하나 = 한 행. 기존 `int_pr_labels` 로직을 테이블로 저장한다.
- 탈락한 안: 리스트 타입 컬럼(쿼리마다 UNNEST가 필요하고 엔진별 문법이 다름, 리스트 내부 값은 통계가 약함) / bronze JSON에서만 처리(bronze vs silver 비교 불가)
- 1단계 확인 항목: 라벨 위치가 `payload.labels`인지 `payload.pull_request.labels`인지 실데이터로 확인

## 2. silver 스키마 (쿼리가 쓰는 칸만)
**silver_events**: event_id(string), event_type(string), created_at(timestamp), actor_id(bigint), actor_login(string), repo_id(bigint), repo_name(string)
- payload에서 꺼낸 칸은 없다. 쿼리 세트가 payload를 쓰지 않기 때문이다.
- 그 결과 bronze vs silver 비교(E5)는 라벨 쿼리에서만 수행한다.

**silver_pr_labels**: event_id, created_at, repo_id, repo_name, actor_id, pr_number(int), label_name(string), label_color(string)

**event_id = string**: 원본 형식을 유지한다. id로 범위 조회를 할 일이 없고, merge 시 파일을 걸러 내는 건 `created_at` 조건이 담당한다. 변환 실패를 처리할 필요도 없다.

## 3. 파티션 키
- **silver_events: `day(created_at)`**
  - 근거: 쿼리 4개가 모두 날짜 기준이다. 매시간 증분 merge(최근 3시간 다시 읽기)가 최근 1~2일 파티션만 건드린다.
  - 탈락: 없음(날짜 조건이 통계에만 의존) / 시간(작은 파일 문제) / 월(하루 조회에도 한 달치를 들여다봄) / 일+이벤트 타입(PushEvent 쏠림으로 작은 파일 발생)
  - 시간 단위 파티션은 작은 파일 실험(E2)용 변형 테이블로만 만든다.
- **silver_pr_labels**: 월 단위 또는 파티션 없음. 실제 크기를 측정한 뒤 결정한다.
  - **결정 (2026-11-28, ADR-022): `day(created_at)`.** 크기가 아니라 증분 방식(날짜 범위 교체)이 기준이다. 파티션이 없으면 매일 DELETE가 삭제 파일을 남긴다.
