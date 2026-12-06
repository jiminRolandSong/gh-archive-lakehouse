-- Parquet 파일 하나를 쓴 프로그램과 행 그룹 수 (bench/inspect_files.py). 파라미터 ? = 파일 경로.
select
    created_by,
    num_rows,
    num_row_groups
from parquet_file_metadata(?)
