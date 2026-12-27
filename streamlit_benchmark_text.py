"""Benchmark 탭의 이름표와 설명 글 (streamlit_benchmark.py가 쓴다, ADR-035).

streamlit_benchmark.py가 300줄을 넘어 나눴다 (CLAUDE.md §4). 로직 없이 글만 둔다.
"""

DUCKDB = "duckdb/silver_day"
ATHENA = "athena/silver_day"
PG_HEAP = "postgres/silver_day/heap"
PG_INDEX = "postgres/silver_day/index"
RUN_NAMES = {
    DUCKDB: "DuckDB",
    ATHENA: "Athena",
    PG_HEAP: "PostgreSQL",
    PG_INDEX: "PostgreSQL + indexes",
}
ENGINE_NAMES = {"duckdb": "DuckDB", "athena": "Athena"}
SCALE_NAMES = {"S": "S · 1 day", "M": "M · 1 week", "L": "L · 1 month"}
MODE_NAMES = {"cold": "Cold (caches emptied)", "warm": "Warm (data in memory)"}
QUERY_NAMES = {
    "q1_trending_repos": "Q1 Trending repos",
    "q2_contributor_retention": "Q2 Contributor retention",
    "q3_language_trends": "Q3 Activity trends",  # 쿼리 이름은 동결, 뜻은 활동 추이 (ADR-034)
    "q4_label_usage": "Q4 PR label usage",
    "q5_one_day": "Q5 One day",
    "q6_one_repo": "Q6 One repo",
    "q7a_all_columns": "Q7a All 7 columns",
    "q7b_two_columns": "Q7b Only 2 columns",
}

# 실험 설명. 결과 숫자는 적지 않고 표와 그래프에 맡긴다
EXPERIMENTS = {
    "E3": {
        "title": "Sorting rows by repo_id",
        "base": "Unsorted",
        "variant": "Sorted by repo_id",
        "why": "Parquet keeps the min and max of each column per row group. Unsorted, the repo "
        "falls inside every row group's range, so nothing can be skipped. Sorted, about one row "
        "group per day matches. Sorted data also compresses better.",
    },
    "E1": {
        "title": "Removing daily partitions",
        "base": "Partitioned by day",
        "variant": "No partitions",
        "why": "Without partitions every file has to be read to find one day. Athena bills by "
        "bytes scanned, so on M the cost grows even though the time does not.",
    },
    "E4": {
        "title": "Reading 2 columns instead of 7",
        "base": "All 7 columns",
        "variant": "2 columns",
        "why": "Parquet stores each column separately, so the engine reads only the columns "
        "the query asks for.",
    },
    "E5": {
        "title": "Parsing raw JSON instead of typed columns",
        "base": "Typed columns (silver)",
        "variant": "Raw JSON (bronze)",
        "why": "The bronze table keeps each event as a JSON string, so every query has to read "
        "and parse the whole string to get one field.",
    },
    "E2a": {
        "title": "More row groups in the same file",
        "base": "1 file, 1 row group per day",
        "variant": "1 file, 24 row groups per day",
        "why": "DuckDB hands work to threads by row group. On S a single row group leaves "
        "nothing to share between threads. M already has 7 files to share, so the effect mostly "
        "disappears.",
    },
    "E2b": {
        "title": "More files, same number of row groups",
        "base": "1 file per day",
        "variant": "24 files per day",
        "why": "At this file count, small files did not slow DuckDB down. The hourly table is "
        "also smaller, which probably explains the small gain. This does not cover tables with "
        "far more files.",
    },
}
