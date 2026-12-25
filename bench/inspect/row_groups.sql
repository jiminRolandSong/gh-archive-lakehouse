-- Parquet 파일 하나의 행 그룹별 행 수·압축 바이트·created_at과 repo_id 범위 (bench/inspect_files.py, ADR-031 결정 3).
-- 파라미터 ? = 로컬 사본의 Parquet 파일 경로. DuckDB 기본 기능(parquet_metadata)이라 확장이 필요 없다.
-- created_at 범위가 좁고 서로 겹치지 않을수록 날짜 조건(Q5)으로 행 그룹을 건너뛸 수 있다.
-- repo_id 범위는 저장소 조건(Q6)용이다 (E3 정렬, ADR-013). 통계 값은 문자열이라 정수로 바꿔 적는다.
select
    row_group_id,
    any_value(row_group_num_rows) as row_count,
    sum(total_compressed_size) as compressed_bytes,
    max(case when path_in_schema = 'created_at' then stats_min_value end) as created_at_min,
    max(case when path_in_schema = 'created_at' then stats_max_value end) as created_at_max,
    max(case when path_in_schema = 'repo_id' then try_cast(stats_min_value as bigint) end) as repo_id_min,
    max(case when path_in_schema = 'repo_id' then try_cast(stats_max_value as bigint) end) as repo_id_max
from parquet_metadata(?)
group by row_group_id
