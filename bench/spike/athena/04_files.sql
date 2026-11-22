-- 스파이크 #6 확인용: 파일 종류별 개수. 02 직후, 03 직후, 05 직후에 각각 실행해서 결과를 기록한다.
-- content: 0 = 데이터 파일. 실측 결과 Athena의 $files에는 데이터 파일만 나온다 (삭제 파일은 08_snapshots.sql로 확인).
SELECT
    content,
    count(*) AS file_count,
    sum(record_count) AS records,
    sum(file_size_in_bytes) AS bytes
FROM gh_archive_spike."silver_spike$files"
GROUP BY content
ORDER BY content;

-- 중복이 없는지: 두 값이 같아야 한다 (03 이후 0~13시)
SELECT count(*) AS row_count, count(DISTINCT event_id) AS distinct_event_id
FROM gh_archive_spike.silver_spike;
