"""대시보드 Benchmark 탭 데이터 테스트 (ADR-035).

화면 숫자가 결과 파일과 어긋나지 않는지, 불안정한 칸에 결론을 쓰지 않는지(ADR-032) 확인한다.
"""

import json

from dashboard_data import OUTPUT_FILE, build_data, engine_line, layout_line
from direction import layout_key


def cell(median, marks=()):
    return {
        "median": median,
        "min": median,
        "max": median,
        "cost_usd": 0.0,
        "marks": list(marks),
    }


def engine_row():
    return {
        "scale": "M",
        "query": "q1",
        "mode": "cold",
        "cells": {
            "duckdb/silver_day": cell(1.0),
            "athena/silver_day": cell(3.0, ["불안정"]),
        },
        "fastest": "duckdb/silver_day",
    }


def layout_row(marks):
    side = {"query": "q5", "median": 1.0, "min": 1.0, "max": 1.0}
    return {
        "experiment": "E1",
        "engine": "duckdb",
        "scale": "M",
        "mode": "cold",
        "base": {"layout": "silver_day", **side},
        "variant": {"layout": "silver_nopart", **side},
        "ratio": 2.0,
        "verdict": "변형이 느림",
        "marks": marks,
    }


def test_committed_file_matches_the_result_files():
    committed = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
    assert committed == build_data(), (
        "python bench/report/dashboard_data.py로 다시 만든다"
    )


def test_engine_line_names_a_winner_only_when_confirmed():
    key = ("M", "q1", "cold")
    clear = {key: {"fastest": "duckdb/silver_day", "ratios": [2.0, 3.0]}}
    unclear = {key: {"fastest": None, "ratios": [1.1, 3.0]}}

    assert engine_line(engine_row(), clear)["confirmed_fastest"] == "duckdb/silver_day"
    line = engine_line(engine_row(), unclear)
    assert line["confirmed_fastest"] is None
    assert line["round_ratios"] is None
    assert line["runs"]["athena/silver_day"]["unstable"]


def test_unstable_layout_line_has_no_verdict_unless_direction_is_confirmed():
    stable = layout_row([])
    unstable = layout_row(["불안정"])
    confirmed = layout_row(["불안정", "방향 확정 1.90~2.10×"])
    directions = {layout_key(confirmed): {"direction": "느림", "ratios": [1.9, 2.1]}}

    assert layout_line(stable, {})["verdict"] == "slower"
    assert layout_line(unstable, {})["verdict"] == "not confirmed"
    line = layout_line(confirmed, directions)
    assert (line["verdict"], line["round_ratios"]) == ("slower", [1.9, 2.1])
