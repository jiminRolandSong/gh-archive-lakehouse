"""README 그림(readme_charts.py)에 쓸 칸과 글. 로직 없이 데이터만 둔다. 측정값은 적지 않는다."""

EXPERIMENT_PANELS = [
    {
        "experiment": "E1",
        "engine": "athena",
        "scale": "M",
        "mode": "cold",
        "query": "q5_one_day",
        "measure": "scan",
        "en": {
            "title": "E1  Remove the daily partitions",
            "measured": "Data Athena scans to read one day of a week",
            "base": "partitioned by day",
            "variant": "no partitions",
        },
        "ko": {
            "title": "E1  날짜 파티션을 없애면",
            "measured": "일주일 중 하루를 읽을 때 Athena가 스캔한 양",
            "base": "날짜별 파티션",
            "variant": "파티션 없음",
        },
    },
    {
        "experiment": "E2a",
        "engine": "duckdb",
        "scale": "S",
        "mode": "cold",
        "query": "q3_language_trends",
        "measure": "time",
        "en": {
            "title": "E2  Split one file into 24 row groups",
            "measured": "DuckDB time, activity trends (Q3), one day",
            "base": "1 row group",
            "variant": "24 row groups",
        },
        "ko": {
            "title": "E2  파일 하나를 행 그룹 24개로 나누면",
            "measured": "DuckDB 시간, 활동 추세(Q3), 하루치",
            "base": "행 그룹 1개",
            "variant": "행 그룹 24개",
        },
    },
    {
        "experiment": "E3",
        "engine": "duckdb",
        "scale": "M",
        "mode": "cold",
        "query": "q6_one_repo",
        "measure": "time",
        "en": {
            "title": "E3  Sort the rows by repository",
            "measured": "DuckDB time to find one repository in a week",
            "base": "unsorted",
            "variant": "sorted",
        },
        "ko": {
            "title": "E3  저장소 순서로 정렬하면",
            "measured": "일주일치에서 저장소 하나를 찾는 DuckDB 시간",
            "base": "정렬 없음",
            "variant": "정렬함",
        },
    },
    {
        "experiment": "E4",
        "engine": "athena",
        "scale": "S",
        "mode": "cold",
        "query": "q7a_all_columns",
        "measure": "scan",
        "en": {
            "title": "E4  Read 2 columns instead of 7",
            "measured": "Data Athena scans, one day",
            "base": "all 7 columns",
            "variant": "2 columns",
        },
        "ko": {
            "title": "E4  7칸 대신 2칸만 읽으면",
            "measured": "Athena가 스캔한 양, 하루치",
            "base": "7칸 모두",
            "variant": "2칸",
        },
    },
    {
        "experiment": "E5",
        "engine": "duckdb",
        "scale": "M",
        "mode": "cold",
        "query": "q4_label_usage",
        "measure": "time",
        "en": {
            "title": "E5  Query raw JSON instead of typed columns",
            "measured": "DuckDB time, PR label usage (Q4), one week",
            "base": "typed columns",
            "variant": "raw JSON",
        },
        "ko": {
            "title": "E5  타입 칸 대신 원본 JSON을 읽으면",
            "measured": "DuckDB 시간, PR 라벨 사용(Q4), 일주일치",
            "base": "타입 칸",
            "variant": "원본 JSON",
        },
    },
]

ENGINE_PANELS = [
    {
        "query": "q7a_all_columns",
        "en": "Read everything (Q7a)",
        "ko": "전체 읽기 (Q7a)",
    },
    {"query": "q5_one_day", "en": "Read one day (Q5)", "ko": "하루만 읽기 (Q5)"},
]

WORDS = {
    "en": {
        "seconds": " s",
        "seconds_axis": "seconds",
        "scales": ["1 day", "1 week", "1 month"],
        "engines": {
            "duckdb/silver_day": "DuckDB (one server)",
            "athena/silver_day": "Athena",
        },
        "unstable_note": "Hollow dot: the two rounds differed by more than the threshold",
    },
    "ko": {
        "seconds": "초",
        "seconds_axis": "초",
        "scales": ["하루", "일주일", "한 달"],
        "engines": {
            "duckdb/silver_day": "DuckDB (서버 한 대)",
            "athena/silver_day": "Athena",
        },
        "unstable_note": "속이 빈 점: 두 회차의 차이가 기준보다 컸던 칸",
    },
}
