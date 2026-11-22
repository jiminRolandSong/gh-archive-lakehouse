# Athena 스파이크 (#6 MERGE·OPTIMIZE, #7 CTAS 정렬)

workgroup `gh-archive-spike`(쿼리당 스캔 상한 10GB)에서 Athena 콘솔로 실행한다. 전체 스캔은 약 1.5GB, 비용은 1센트 안팎이다.
Athena 콘솔은 한 번에 SQL 문 하나만 실행한다. 파일에 문이 여러 개면 하나씩 선택해서 실행한다.
전제: S3 raw에 2026-07-22가 올라가 있어야 한다. `<RAW_BUCKET>`, `<SPIKE_BUCKET>`은 실제 이름으로 바꾼다.
결과는 `docs/spike/phase1-results.md`의 "#6·#7 상세"에 있다.

| 순서 | 파일 | 확인하는 것 |
|---|---|---|
| 1 | `01_raw_events_external.sql` | raw 외부 테이블, 14시 행 수 |
| 2 | `02_silver_ctas.sql` → `04_files.sql` | CTAS 직후 데이터 파일 |
| 3 | `03_merge.sql` → `04_files.sql`, `08_snapshots.sql` | MERGE가 위치 삭제 파일을 만드는지, 중복 없는지 |
| 4 | `05_optimize.sql` → `04_files.sql`, `08_snapshots.sql` | OPTIMIZE 뒤 데이터·삭제 파일 |
| 5 | `09_vacuum.sql` | VACUUM이 매달린 삭제 파일을 지우는지 |
| 6 | `10_partition_delete.sql` → `08_snapshots.sql` | 파티션 전체 DELETE가 삭제 파일 없이 처리되는지 |
| 7 | `06_sort_ctas.sql` → `07_bounds.sql` | CTAS ORDER BY가 파일별 repo_id 범위를 나누는지 |

스파이크가 끝나면 `terraform destroy`로 테이블과 파일이 모두 지워진다 (스파이크 버킷 force_destroy, Glue DB 삭제).
