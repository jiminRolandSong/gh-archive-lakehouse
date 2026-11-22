-- 스파이크 #6 4/4: 어제 파티션 컴팩션(ADR-007)과 같은 형태. 실행 후 04_files.sql을 다시 돌린다.
OPTIMIZE gh_archive_spike.silver_spike REWRITE DATA USING BIN_PACK
WHERE created_at >= TIMESTAMP '2026-07-22 00:00:00'
  AND created_at < TIMESTAMP '2026-07-23 00:00:00';
