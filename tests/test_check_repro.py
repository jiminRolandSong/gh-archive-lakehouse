"""재현성 판정 테스트 (ADR-028 결정 2).

판정이 너그러우면 흔들리는 측정이 정식 결과로 남고, 까다로우면 짧은 쿼리가 잡음 때문에 계속 실패한다.
"""

import pytest
from check_repro import compare, summarize_round


def cell(engine, median, answers=((10, "a"),), scanned=()):
    return {
        "engine": engine,
        "median": median,
        "answers": list(answers),
        "bytes_scanned": list(scanned),
    }


@pytest.mark.parametrize(
    ("engine", "m1", "m2", "passed"),
    [
        ("duckdb", 10.0, 10.4, True),  # 3.9%
        ("duckdb", 10.0, 11.0, False),  # 9.5%
        ("duckdb", 0.10, 0.14, True),  # 33%지만 0.04초 차이 → 짧은 쿼리 예외
        ("postgres", 60.0, 66.0, False),  # 9.5%
        ("athena", 3.0, 3.4, True),  # 12.5%
        ("athena", 5.0, 6.0, False),  # 18%, 1초
        ("athena", 1.6, 2.0, True),  # 22%지만 0.4초 → 예외
    ],
)
def test_thresholds(engine, m1, m2, passed):
    assert compare(cell(engine, m1), cell(engine, m2))["passed"] is passed


def test_different_answers_fail_even_if_time_is_close():
    result = compare(cell("duckdb", 1.0), cell("duckdb", 1.0, answers=((10, "b"),)))
    assert not result["passed"]


def test_different_scan_bytes_fail():
    result = compare(
        cell("athena", 3.0, scanned=(100,)), cell("athena", 3.0, scanned=(101,))
    )
    assert not result["passed"]


def test_summarize_round_uses_median_per_cell():
    rows = [
        {
            "engine": "duckdb",
            "layout_id": "silver_day",
            "scale": "m",
            "query": "q1",
            "mode": "warm",
            "client_seconds": s,
            "result_rows": 5,
            "result_hash": "h",
        }
        for s in [1.0, 3.0, 2.0]
    ]
    summary = summarize_round(rows)
    assert summary[("duckdb/silver_day", "M", "q1", "warm")]["median"] == 2.0


def timed_row(**extra):
    return {
        "engine": "postgres",
        "layout_id": "silver_day",
        "pg_layout": "index",
        "scale": "L",
        "query": "q1",
        "mode": "cold",
        **extra,
    }


def test_over_limit_must_happen_in_both_rounds():
    finished = timed_row(client_seconds=500.0, result_rows=5, result_hash="h")
    # 앞선 반복이 끝났어도 한 번 넘으면 그 칸은 "10분 초과"다 (ADR-033 결정 8)
    over = summarize_round([finished, timed_row(timed_out=True)])
    within = summarize_round([finished])
    key = ("postgres/silver_day/index", "L", "q1", "cold")
    assert compare(over[key], over[key])["passed"]
    assert not compare(over[key], within[key])["passed"]
    assert not compare(within[key], over[key])["passed"]
