-- 스파이크 #6: VACUUM이 매달린 삭제 파일을 지우는지. 테스트용으로 스냅샷 보관을 60초로 줄인다.
ALTER TABLE gh_archive_spike.silver_spike SET TBLPROPERTIES ('vacuum_max_snapshot_age_seconds' = '60');

VACUUM gh_archive_spike.silver_spike;

SELECT * FROM gh_archive_spike."silver_spike$manifests";
-- S3 실제 파일: aws s3 ls --recursive s3://<SPIKE_BUCKET>/warehouse/silver_spike/data/
