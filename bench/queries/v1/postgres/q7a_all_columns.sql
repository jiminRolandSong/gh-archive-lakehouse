-- Q7a 모든 칸 읽기 (PostgreSQL, ADR-014, ADR-029). 실험 E4(컬럼 저장)의 "SELECT *" 쪽.
-- 7칸을 모두 실제로 읽어야 답할 수 있는 집계를 한 행으로 돌려준다 (수백만 행 전송 시간을 빼기 위해).
-- 파일 통계(min/max, null 수)만으로 답할 수 있는 count(*)·max()는 쓰지 않는다.
-- 문자열은 글자 수 합, 숫자는 합, 시각은 시(hour) 합. null은 합에서 빠진다 (모든 엔진 같음).
-- Q7b의 두 칸(repo_id_sum, event_type_chars)은 여기에도 있어 두 결과를 맞춰 볼 수 있다.
-- 읽는 테이블: silver_events (실행기가 search_path로 규모·레이아웃별 스키마를 고른다, ADR-029)
select
    sum(length(event_id)) as event_id_chars,
    sum(length(event_type)) as event_type_chars,
    -- PostgreSQL의 extract는 numeric을 돌려준다. 정수로 바꿔 다른 엔진과 같은 타입으로 더한다.
    sum(cast(extract(hour from created_at) as integer)) as created_at_hour_sum,
    sum(actor_id) as actor_id_sum,
    sum(length(actor_login)) as actor_login_chars,
    sum(repo_id) as repo_id_sum,
    sum(length(repo_name)) as repo_name_chars
from silver_events
