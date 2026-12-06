-- Parquet 파일 하나의 칸별 압축·비압축 바이트와 인코딩 (bench/inspect_files.py, ADR-031 결정 3).
-- 파라미터 ? = 로컬 사본의 Parquet 파일 경로. 같은 행인데 레이아웃마다 크기가 다른 이유를 칸 단위로 본다.
select
    path_in_schema as column_name,
    sum(total_compressed_size) as compressed_bytes,
    sum(total_uncompressed_size) as uncompressed_bytes,
    string_agg(distinct encodings, ' / ') as encodings
from parquet_metadata(?)
group by path_in_schema
