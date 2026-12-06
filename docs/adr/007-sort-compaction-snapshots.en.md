# ADR-007: Sorting, compaction, snapshot retention, incremental method

[한국어](007-sort-compaction-snapshots.md) · English (translation; the Korean version is the source)

- Status: Accepted (2026-11-16). **Revised 2026-11-29**: OPTIMIZE removed (§3). **Revised 2026-11-28**: phase 1 spike (#6, #7) results applied, incremental method = partition replacement added
- Questions resolved: Q2-10 (sorting), Q2-11 (file size), Q2-12 (snapshot retention), details of Q2-7 (running compaction)

## 1. Sort key = none (base pipeline)
- Sorting is treated **only as an experiment variable (E3: no sort vs repo_id)**.
- Rationale: making an uncertain feature the default ties the pipeline to that uncertainty. If the experiment shows a large effect, it becomes the default then ("measure, then decide").
- **Spike #7 result (2026-11-22)**: even with `ORDER BY repo_id` in an Athena CTAS, the repo_id ranges of the 3 files overlapped almost entirely (the max was about 1.309 billion in all three files). Useless for file-level skipping. How to build a sorted table is in ADR-013.

## 2. Incremental method = replace one day's partition (added 2026-11-28)
- Every day dbt **deletes yesterday's whole partition and inserts it again** (`DELETE` that day → `INSERT`).
- Rationale (spike #6):
  - MERGE uses merge-on-read and creates **position delete files** (1 delete file per MERGE, 329,270 entries).
  - Compacting data files with OPTIMIZE (BIN_PACK) leaves the delete files in the metadata, and VACUUM doesn't remove them either (dangling deletes). Iceberg 1.6.1's `rewrite_position_delete_files` can remove them, but Athena is based on Iceberg 1.4.2 and doesn't offer that procedure in SQL. With a daily MERGE, one delete file per day would pile up forever.
  - DELETE of a whole day's partition was handled with metadata only, **with no delete files**, and the leftover dangling delete files were cleaned up too.
- Properties: re-running causes no duplicates (idempotent). GH Archive events never change, so row-level UPDATE isn't needed. Fits running once a day (ADR-015).
- Rejected: MERGE over non-overlapping ranges (needs extra checking that no delete files appear, and duplicate prevention on re-runs depends on the MERGE condition).
- The implementation (a dbt-athena incremental strategy or a `pre_hook` DELETE + append) is checked in phase 3. Check: after a run, `total-delete-files` in the `$snapshots` summary is 0.

## 3. Compaction = daily, yesterday's partition only
- Every day only yesterday's partition is compacted with Athena `OPTIMIZE ... REWRITE DATA USING BIN_PACK`. Today's partition, still being written, is not touched.
- Target file size: Iceberg default (512 MB).
- Spike #6: OPTIMIZE merged one day's 2 data files into 1 (49.0 MB) in 6.3 s, scanning 52.4 MB.
- Writing a whole day at once with partition replacement may leave only a few files from the start, so OPTIMIZE may have little to do. It is cheap, so it stays; after seeing the real file counts in phase 3, it is removed if unnecessary.
- Rejected: weekly (the last few days would stay as small files) / never (gets slower over time)
- **Revised 2026-11-29 (ADR-024): OPTIMIZE removed from the daily job.** Writing each day at once with partition replacement left every bronze and silver day partition with 1 data file (32 partitions checked). Nothing to merge.
- The "small files" side of E2 (small files vs after compaction) is built as an experimental variant table (ADR-013). When counting files, delete files are counted separately. Athena `$files` shows only data files, so delete files are checked with the `$snapshots` summary and `$manifests`.

## 4. Snapshot retention = 7 days
- Every day right after compaction, Athena `VACUUM` removes snapshots older than 7 days and unreferenced files.
- Rationale: time-travel demos are possible. So is an incident scenario where "data dbt wrote wrongly is found a few days later and rolled back with a snapshot" (connects to the DBRE story).
- Spike #6: VACUUM deleted the replaced old data files from S3. Delete files remain as long as the current snapshot references them (the reason §2 chose partition replacement).
- Cost: pre-compaction files remain for 7 days, adding a few GB of storage.
- Rejected: 1 day (a mistake found late can't be undone) / 30 days (too much at this scale)
- The snapshot accumulation experiment (E6) was dropped (ADR-013).

## In the DAG
Daily task order: `dbt build` (replace yesterday's partition) → `VACUUM` (7 days) → insights (OPTIMIZE was removed on 2026-11-29, ADR-024)
