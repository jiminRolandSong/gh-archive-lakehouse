-- Q7b 필요한 칸만 읽기 (PostgreSQL, ADR-014, ADR-029). 실험 E4(컬럼 저장)의 "필요한 칸만" 쪽.
-- Q7a와 같은 종류의 계산을 2칸(숫자 1, 문자열 1)으로만 한다. 값은 Q7a의 같은 이름 칸과 같아야 한다.
-- 읽는 테이블: silver_events (실행기가 search_path로 규모·레이아웃별 스키마를 고른다, ADR-029)
select
    sum(repo_id) as repo_id_sum,
    sum(length(event_type)) as event_type_chars
from silver_events
