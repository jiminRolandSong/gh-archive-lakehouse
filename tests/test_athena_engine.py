"""Athena 실행기의 계산 부분 테스트 (AWS 접속 없음).

Athena는 값을 모두 문자열로 준다. 문자열로 받은 결과가 DuckDB 결과와 같은 해시를 내지 못하면
엔진 간 정합성 검사(CLAUDE.md §5-7)가 같은 답을 다르다고 판정한다.
비용 계산이 틀리면 비용 표가 조용히 어긋난다.
"""

from datetime import date

import pytest
from athena_engine import (
    QUERIES,
    QUERY_DIR,
    execution_metrics,
    official_problems,
    query_cost_usd,
    rows_from_pages,
)
from common import result_fingerprint


def page(*rows):
    return {"ResultSet": {"Rows": [{"Data": list(cells)} for cells in rows]}}


def test_rows_skip_header_only_on_first_page():
    header = [{"VarCharValue": "event_type"}, {"VarCharValue": "event_count"}]
    first = page(header, [{"VarCharValue": "PushEvent"}, {"VarCharValue": "3"}])
    second = page([{"VarCharValue": "ForkEvent"}, {"VarCharValue": "1"}])
    assert rows_from_pages([first, second]) == [("PushEvent", "3"), ("ForkEvent", "1")]


def test_null_cells_become_none():
    header = [{"VarCharValue": "a"}, {"VarCharValue": "b"}]
    assert rows_from_pages([page(header, [{"VarCharValue": "1"}, {}])]) == [("1", None)]


def test_string_results_hash_like_typed_results():
    # DuckDB는 date·int(큰 합은 int128)로, Athena는 문자열로 준다. 해시가 같아야 한다.
    typed = [
        (date(2026, 7, 22), "PushEvent", 3679042, None),
        (date(2026, 7, 21), "x", 4861416202880827, 5),
    ]
    strings = [
        ("2026-07-22", "PushEvent", "3679042", None),
        ("2026-07-21", "x", "4861416202880827", "5"),
    ]
    assert result_fingerprint(typed) == result_fingerprint(strings)


def test_cost_uses_10mb_minimum():
    assert query_cost_usd(1000, 5.0, 10) == pytest.approx(10 / 1024**2 * 5.0)


def test_cost_rounds_up_to_whole_mb():
    one_mb_and_a_bit = 1024**2 + 1
    assert query_cost_usd(11 * one_mb_and_a_bit, 5.0, 10) == pytest.approx(
        12 / 1024**2 * 5.0
    )


def test_execution_metrics_converts_millis():
    execution = {
        "Statistics": {
            "EngineExecutionTimeInMillis": 1500,
            "TotalExecutionTimeInMillis": 1800,
            "QueryQueueTimeInMillis": 100,
            "QueryPlanningTimeInMillis": 200,
            "ServiceProcessingTimeInMillis": 50,
            "DataScannedInBytes": 123,
            "ResultReuseInformation": {"ReusedPreviousResult": False},
        }
    }
    metrics = execution_metrics(execution)
    assert metrics["engine_seconds"] == 1.5
    assert metrics["total_seconds"] == 1.8
    assert metrics["bytes_scanned"] == 123
    assert metrics["result_reused"] is False


def test_official_allowed_only_on_clean_ec2():
    assert official_problems("Linux", "m7i.xlarge", "m7i.xlarge", False) == []
    assert official_problems("Windows", None, "m7i.xlarge", False) != []


def test_every_query_has_a_sql_file():
    assert sorted(p.stem for p in QUERY_DIR.glob("*.sql")) == sorted(QUERIES)


def test_athena_queries_match_duckdb_query_names():
    duckdb_dir = QUERY_DIR.parent / "duckdb"
    assert sorted(p.name for p in QUERY_DIR.glob("*.sql")) == sorted(
        p.name for p in duckdb_dir.glob("*.sql")
    )
