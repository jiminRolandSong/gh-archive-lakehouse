# Runbook: restoring wrongly written data (Iceberg snapshots)

[한국어](iceberg-restore.md) · English

The procedure for when a bad dbt run or a manual query has written wrong data into bronze, silver or gold (ADR-007, 022).
A person runs the commands. **This has not been practiced yet.** Before using it for real, check it once with the "Drill" below.
This is a translation of the Korean original; if the two differ, the Korean version is the source.

## Things to know
- Iceberg keeps a snapshot for every write. The daily job's `maintain_tables` **deletes snapshots older than 7 days** (`vacuum_max_snapshot_age_seconds`, ADR-007). Method 2 only works if the problem is found within 7 days.
- **Athena has no command that rolls a table back to an earlier snapshot.** It can **read** an earlier snapshot (`FOR VERSION AS OF`, `FOR TIMESTAMP AS OF`) and list snapshots (`$snapshots`, `$history`) ([AWS documentation](https://docs.aws.amazon.com/prescriptive-guidance/latest/apache-iceberg-on-aws/working-with-iceberg-tables-by-using-athena-sql-queries.html)).
- So restoring means "rebuild" (method 1) or "copy back from an earlier snapshot" (method 2).
- While restoring, avoid the daily job's run time (03:30 UTC) so it doesn't overwrite the same dates.

## 0. Find the scope
```sql
-- what was written when (recent snapshots)
select committed_at, snapshot_id, parent_id, operation, summary
from "gh_archive_silver"."silver_events$snapshots"
order by committed_at desc
limit 20;
```
- Find the snapshot that wrote the wrong data and the one just before it (`parent_id`).
- Find which dates (`day(created_at)` partitions) are wrong. Compare with the earlier snapshot:
```sql
select date(created_at) as day, count(*) as row_count
from "gh_archive_silver"."silver_events" for version as of <previous snapshot_id>
where created_at >= timestamp 'YYYY-MM-DD 00:00:00' and created_at < timestamp 'YYYY-MM-DD 00:00:00'
group by 1 order by 1;
-- run the same query without "for version as of" (current state) and compare
```

## 1. Rebuild (consider this first)
The raw files are still in S3, and the dbt incremental deletes and re-inserts a date range (ADR-022). After fixing the cause, re-running the wrong dates rebuilds bronze → silver → gold.
- Procedure: step 3 of the [daily job failure runbook](daily-job-failure.en.md) (with the wrong date range in START_DAY, END_DAY)
- Pros: doesn't depend on the snapshot retention period. It is the normal path and already verified (phase 3 idempotency check: re-running 07-22 gave the same row count and 0 delete files).
- When it doesn't work: the cause isn't fixed yet, or the raw data itself is wrong.

## 2. Copy back from an earlier snapshot
Delete only the wrong dates and re-insert the same dates from the previous snapshot. Use whole days (partitions) as the range.
```sql
-- (1) count the rows that will be inserted
select count(*) from "gh_archive_silver"."silver_events" for version as of <previous snapshot_id>
where created_at >= timestamp 'YYYY-MM-DD 00:00:00' and created_at < timestamp 'YYYY-MM-DD 00:00:00';

-- (2) delete the wrong dates
delete from "gh_archive_silver"."silver_events"
where created_at >= timestamp 'YYYY-MM-DD 00:00:00' and created_at < timestamp 'YYYY-MM-DD 00:00:00';

-- (3) insert the same dates from the previous snapshot
insert into "gh_archive_silver"."silver_events"
select * from "gh_archive_silver"."silver_events" for version as of <previous snapshot_id>
where created_at >= timestamp 'YYYY-MM-DD 00:00:00' and created_at < timestamp 'YYYY-MM-DD 00:00:00';
```
- If `silver_pr_labels` is wrong for the same dates, do the same there. The gold marts recompute 90 days every day (ADR-023), so after restoring silver, one daily job run brings them back in line.
- Between (2) and (3) those dates are empty. Streamlit reads only the export files, so the dashboard doesn't change in between (ADR-026).

## 3. Verify
- The per-day row counts from step 0 match the previous snapshot
- dbt tests: `dbt test --select silver_events silver_pr_labels`
- New delete and append snapshots appear in `$snapshots`

## Drill (once, before first real use)
Practice method 2 on a copy instead of the production table. For example: copy one day of silver into a drill table with Athena CTAS (e.g. `gh_archive_silver.restore_drill`) → delete some of that day's rows → restore with steps 0, 2 and 3 → compare row counts → remove the drill table with `drop table`.
Don't use the frozen benchmark tables (`gh_archive_bench_*`), which must not change. The cost for one day (about 117 MB) is under 1 cent.
Add the date and result of the drill to this document.
