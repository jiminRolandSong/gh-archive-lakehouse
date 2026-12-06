# 런북: 잘못 쓴 데이터를 이전 상태로 되돌리기 (Iceberg 스냅샷)

한국어 · [English](iceberg-restore.en.md)

잘못된 dbt 실행이나 손으로 한 쿼리가 bronze·silver·gold에 틀린 데이터를 썼을 때의 절차다 (ADR-007, 022).
명령은 사람이 실행한다. **아직 실제로 연습하지 않았다.** 처음 쓸 때는 아래 "연습" 절차로 먼저 확인한다.

## 알아 둘 것
- Iceberg는 쓸 때마다 스냅샷을 남긴다. 매일 작업의 `maintain_tables`가 **7일보다 오래된 스냅샷을 지운다** (`vacuum_max_snapshot_age_seconds`, ADR-007). 7일 안에 발견해야 2번 방법을 쓸 수 있다.
- **Athena는 테이블을 이전 스냅샷으로 되돌리는 명령(rollback)을 지원하지 않는다.** 이전 스냅샷을 **읽는 것**(`FOR VERSION AS OF`, `FOR TIMESTAMP AS OF`)과 스냅샷 목록(`$snapshots`, `$history`)은 된다 ([AWS 문서](https://docs.aws.amazon.com/prescriptive-guidance/latest/apache-iceberg-on-aws/working-with-iceberg-tables-by-using-athena-sql-queries.html)).
- 그래서 되돌리기는 "다시 만들기"(1번) 또는 "이전 스냅샷에서 복사해 넣기"(2번)로 한다.
- 되돌리는 동안 매일 작업이 같은 날짜를 덮어쓰지 않게, 작업 시각(03:30 UTC = 한국 12:30)을 피한다.

## 0. 범위를 파악한다
```sql
-- 언제 무엇이 쓰였나 (최근 스냅샷)
select committed_at, snapshot_id, parent_id, operation, summary
from "gh_archive_silver"."silver_events$snapshots"
order by committed_at desc
limit 20;
```
- 틀린 데이터를 쓴 스냅샷과 그 직전(`parent_id`) 스냅샷을 찾는다.
- 어느 날짜(`day(created_at)` 파티션)가 틀렸는지 확인한다. 이전 스냅샷과 비교:
```sql
select date(created_at) as day, count(*) as row_count
from "gh_archive_silver"."silver_events" for version as of <직전 snapshot_id>
where created_at >= timestamp 'YYYY-MM-DD 00:00:00' and created_at < timestamp 'YYYY-MM-DD 00:00:00'
group by 1 order by 1;
-- 같은 쿼리를 for version as of 없이 (현재) 돌려 비교
```

## 1. 다시 만들기 (먼저 고려)
raw 파일은 S3에 그대로 있고, dbt 증분은 날짜 범위를 지우고 다시 넣는다 (ADR-022). 원인을 고친 뒤 틀린 날짜를 다시 돌리면 bronze → silver → gold가 다시 만들어진다.
- 절차: [매일 작업 실패 런북](daily-job-failure.md) 3번 (START_DAY·END_DAY에 틀린 날짜 범위)
- 장점: 스냅샷 보관 기간과 상관없다. 평소 쓰는 경로라 이미 검증돼 있다 (3단계 멱등성 확인: 07-22 재실행 행 수 같음, 삭제 파일 0).
- 안 되는 경우: 원인을 아직 못 고쳤거나, raw 자체가 틀렸을 때.

## 2. 이전 스냅샷에서 복사해 넣기
틀린 날짜만 지우고, 직전 스냅샷의 같은 날짜를 다시 넣는다. 날짜 범위는 하루 단위(파티션)로 맞춘다.
```sql
-- (1) 넣을 행 수를 먼저 센다
select count(*) from "gh_archive_silver"."silver_events" for version as of <직전 snapshot_id>
where created_at >= timestamp 'YYYY-MM-DD 00:00:00' and created_at < timestamp 'YYYY-MM-DD 00:00:00';

-- (2) 틀린 날짜를 지운다
delete from "gh_archive_silver"."silver_events"
where created_at >= timestamp 'YYYY-MM-DD 00:00:00' and created_at < timestamp 'YYYY-MM-DD 00:00:00';

-- (3) 직전 스냅샷에서 같은 날짜를 넣는다
insert into "gh_archive_silver"."silver_events"
select * from "gh_archive_silver"."silver_events" for version as of <직전 snapshot_id>
where created_at >= timestamp 'YYYY-MM-DD 00:00:00' and created_at < timestamp 'YYYY-MM-DD 00:00:00';
```
- `silver_pr_labels`도 같은 날짜가 틀렸으면 같은 방법으로 한다. gold 마트는 매일 90일을 다시 계산하므로(ADR-023), silver를 되돌린 뒤 매일 작업을 한 번 돌리면 맞춰진다.
- (2)와 (3) 사이에는 그 날짜가 비어 있다. Streamlit은 내보내기 파일만 읽으므로 그 사이에 화면은 바뀌지 않는다 (ADR-026).

## 3. 확인한다
- 0번의 날짜별 행 수가 직전 스냅샷과 같음
- dbt 테스트: `dbt test --select silver_events silver_pr_labels`
- `$snapshots`에 delete·append 스냅샷이 새로 생겼는지

## 연습 (처음 쓰기 전에 한 번)
운영 테이블 대신 복사본으로 2번을 연습한다. 예: silver의 하루치를 Athena CTAS로 연습용 테이블(예: `gh_archive_silver.restore_drill`)에 복사 → 그날 행 일부를 지움 → 0·2·3번으로 되돌림 → 행 수 비교 → `drop table`로 연습용 테이블 삭제.
벤치마크 고정 테이블(`gh_archive_bench_*`)은 바꾸면 안 되므로 쓰지 않는다. 비용은 하루치(약 117MB) 기준 1센트 이하다.
연습한 날짜와 결과를 이 문서에 덧붙인다.
