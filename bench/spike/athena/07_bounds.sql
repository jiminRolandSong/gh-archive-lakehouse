-- 스파이크 #7 확인: 파일별 repo_id 최소·최대 (repo_id의 Iceberg 필드 ID = 6).
-- Athena의 $files에는 readable_metrics 칸이 없다 (COLUMN_NOT_FOUND). lower_bounds/upper_bounds 맵을 쓴다.
SELECT 'unsorted' AS layout, file_path, record_count,
       lower_bounds[6] AS repo_id_min, upper_bounds[6] AS repo_id_max
FROM gh_archive_spike."silver_unsorted$files"
UNION ALL
SELECT 'sorted', file_path, record_count, lower_bounds[6], upper_bounds[6]
FROM gh_archive_spike."silver_sorted$files"
ORDER BY 1, 4;
