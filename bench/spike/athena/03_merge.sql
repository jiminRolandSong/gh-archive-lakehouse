-- 스파이크 #6 2/4: dbt 증분처럼 겹치는 구간(10~13시)을 MERGE
-- 10·11시는 이미 있으므로 UPDATE(→ 삭제 표시 파일 예상), 12·13시는 INSERT
MERGE INTO gh_archive_spike.silver_spike AS t
USING (
    SELECT
        id AS event_id,
        type AS event_type,
        CAST(from_iso8601_timestamp(created_at) AS timestamp(6)) AS created_at,
        actor.id AS actor_id,
        actor.login AS actor_login,
        repo.id AS repo_id,
        repo.name AS repo_name
    FROM gh_archive_spike.raw_events
    WHERE year = 2026 AND month = 7 AND day = 22 AND hour BETWEEN 10 AND 13
) AS s
ON t.event_id = s.event_id
   AND t.created_at >= TIMESTAMP '2026-07-22 10:00:00'
WHEN MATCHED THEN UPDATE SET
    event_type = s.event_type,
    created_at = s.created_at,
    actor_id = s.actor_id,
    actor_login = s.actor_login,
    repo_id = s.repo_id,
    repo_name = s.repo_name
WHEN NOT MATCHED THEN INSERT
    (event_id, event_type, created_at, actor_id, actor_login, repo_id, repo_name)
    VALUES (s.event_id, s.event_type, s.created_at, s.actor_id, s.actor_login, s.repo_id, s.repo_name);
