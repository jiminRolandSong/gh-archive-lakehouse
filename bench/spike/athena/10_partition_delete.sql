-- 스파이크 #6 추가: 하루 파티션 전체 DELETE가 삭제 파일 없이(파일 단위로) 처리되는지.
-- 3단계 dbt 증분 방식(파티션 지우고 다시 넣기)의 근거. 실행 후 08_snapshots.sql을 다시 돌린다.
DELETE FROM gh_archive_spike.silver_spike
WHERE created_at >= TIMESTAMP '2026-07-22 00:00:00'
  AND created_at < TIMESTAMP '2026-07-23 00:00:00';
