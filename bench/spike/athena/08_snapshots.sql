-- 스파이크 #6 확인: 스냅샷별 데이터·삭제 파일 수. Athena의 $files는 데이터 파일만 보여 주므로
-- 삭제 파일은 여기(스냅샷 요약)와 $manifests로 확인한다.
SELECT
    committed_at,
    operation,
    summary['added-data-files']            AS added_data_files,
    summary['added-position-delete-files'] AS added_delete_files,
    summary['total-data-files']            AS total_data_files,
    summary['total-delete-files']          AS total_delete_files,
    summary['total-position-deletes']      AS total_position_deletes,
    summary['total-records']               AS total_records
FROM gh_archive_spike."silver_spike$snapshots"
ORDER BY committed_at;
