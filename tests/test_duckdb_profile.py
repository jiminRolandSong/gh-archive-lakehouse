"""DuckDB 프로파일 기록의 계산 부분 테스트 (DuckDB 없음).

스캔 연산자를 놓치면 "몇 개 파일·몇 행을 읽었나"라는 E1·E2 근거가 비어 버린다.
"""

from duckdb_profile import query_level_metrics, scan_operators

PROFILE = {
    "latency": 0.5,
    "query_name": "select ...",
    "rows_returned": 16,
    "children": [
        {
            "operator_name": "HASH_GROUP_BY",
            "children": [
                {
                    "operator_name": "PROJECTION",
                    "children": [
                        {
                            "operator_name": "READ_PARQUET",
                            "operator_type": "TABLE_SCAN",
                            "extra_info": {
                                "Function": "ICEBERG_SCAN",
                                "Total Files Read": "1",
                            },
                            "operator_rows_scanned": 3927554,
                            "children": [],
                        }
                    ],
                }
            ],
        },
        {"operator_name": "SEQ_SCAN", "operator_type": "TABLE_SCAN", "children": []},
        {"operator_name": "PROJECTION", "operator_type": "PROJECTION", "children": []},
    ],
}


def test_scan_operators_walks_whole_tree():
    scans = scan_operators(PROFILE)
    # DuckDB 1.5.5의 실제 모양: read_parquet = operator_name READ_PARQUET, operator_type TABLE_SCAN
    assert [s["operator_name"] for s in scans] == ["READ_PARQUET", "SEQ_SCAN"]
    assert scans[0]["operator_rows_scanned"] == 3927554
    assert scans[0]["extra_info"]["Total Files Read"] == "1"


def test_query_level_metrics_drops_children():
    assert query_level_metrics(PROFILE) == {"latency": 0.5, "rows_returned": 16}


def test_relative_paths_strips_repo_root_from_windows_paths():
    from duckdb_profile import relative_paths

    profile = {
        "extra_info": {
            "Filename(s)": "C:/Users/me/repo/data/bench/silver_day_s/silver_events\\data/x.parquet"
        },
        "children": [
            {"extra_info": {"Filename(s)": ["C:/Users/me/repo/data/a.parquet"]}}
        ],
        "latency": 0.5,
    }
    cleaned = relative_paths(profile, "C:/Users/me/repo")
    assert (
        cleaned["extra_info"]["Filename(s)"]
        == "data/bench/silver_day_s/silver_events/data/x.parquet"
    )
    assert cleaned["children"][0]["extra_info"]["Filename(s)"] == ["data/a.parquet"]
    assert cleaned["latency"] == 0.5
