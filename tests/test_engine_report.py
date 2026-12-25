"""6단계 엔진 비교 리포트 계산 테스트 (결과 파일 없음).

실행 이름이 섞이면 PG 힙과 인덱스, ADR-028 설정과 기본값, DuckDB 로컬과 S3가 한 칸에 합쳐져
엔진 비교 표가 틀린다. Snowflake 기준값은 정식 측정(EC2)이 아니어도 "이전 구조"로 들어가야 한다.
"""

import pytest
from engine_calc import (
    breakeven_table,
    ec2_fixed_hourly,
    engine_rows,
    engine_run_name,
    latest_engine_runs,
    main_table,
    network_share,
    pair_table,
    pg_load_summary,
)
from engine_markdown import line_cell_text


def row(engine, query, mode, seconds, run_id="r1", scale="M", **extra):
    return {
        "official": True,
        "engine": engine,
        "layout_id": "silver_day",
        "scale": scale,
        "query": query,
        "mode": mode,
        "client_seconds": seconds,
        "run_id": run_id,
        "cost_usd": 0.0,
        "result_rows": 1,
        "result_hash": "h",
        **extra,
    }


def test_engine_run_names_separate_pg_layout_settings_and_s3():
    assert (
        engine_run_name(row("postgres", "q1", "cold", 1, pg_layout="heap"))
        == "postgres/silver_day/heap"
    )
    assert (
        engine_run_name(
            row(
                "postgres", "q1", "cold", 1, pg_layout="index", pg_settings_id="default"
            )
        )
        == "postgres/silver_day/index/default"
    )
    assert (
        engine_run_name(row("duckdb", "q1", "cold", 1, data_location_id="s3"))
        == "duckdb/silver_day/s3"
    )
    assert engine_run_name(row("athena", "q1", "cold", 1)) == "athena/silver_day"


def test_engine_rows_keeps_official_silver_day_and_snowflake():
    snowflake = {
        **row("snowflake_native", "q1", "cold", 2.0),
        "layout_id": "snowflake_native",
    }
    del snowflake["official"]
    rows = [
        row("duckdb", "q1", "cold", 1.0),
        {**row("duckdb", "q1", "cold", 1.0), "official": False},  # 노트북
        {
            **row("duckdb", "q5", "cold", 1.0),
            "layout_id": "silver_nopart",
        },  # 5단계 변형
        snowflake,
        {"official": True, "engine": "postgres", "run_id": "r1"},  # 적재 기록
    ]
    picked = engine_rows(rows, since="r0")
    assert [r["engine"] for r in picked] == ["duckdb", "snowflake_native"]


def test_engine_rows_until_drops_later_runs_but_keeps_snowflake():
    snowflake = {**row("snowflake_native", "q1", "cold", 1.0), "run_id": "r9"}
    del snowflake["official"]
    rows = [
        {**row("duckdb", "q1", "cold", 1.0), "run_id": "r2"},
        {**row("duckdb", "q1", "cold", 1.0), "run_id": "r3"},
        snowflake,
    ]
    picked = engine_rows(rows, since=None, until="r3")
    assert [(r["engine"], r["run_id"]) for r in picked] == [
        ("duckdb", "r2"),
        ("snowflake_native", "r9"),
    ]


def test_main_table_picks_fastest_and_keeps_pg_layouts_apart():
    rows = [
        row("duckdb", "q1", "warm", 3.0),
        row("athena", "q1", "warm", 4.0, bytes_scanned=100),
        row("postgres", "q1", "warm", 22.0, pg_layout="heap"),
        row("postgres", "q1", "warm", 31.0, pg_layout="index"),
        row("postgres", "q1", "warm", 16.0, pg_layout="heap", pg_settings_id="default"),
    ]
    lines = main_table(latest_engine_runs(rows), set(), set())
    assert len(lines) == 1
    cells = lines[0]["cells"]
    assert (
        cells["postgres/silver_day/heap"]["median"] == 22.0
    )  # 기본값(16초)과 섞이지 않는다
    assert cells["postgres/silver_day/index"]["median"] == 31.0
    assert cells["athena/silver_day"]["bytes_scanned"] == 100
    assert lines[0]["fastest"] == "duckdb/silver_day"


def test_main_table_marks_unstable_by_run_label():
    rows = [row("athena", "q5", "cold", 2.8)]
    unstable = {("athena/silver_day", "M", "q5", "cold")}
    [line] = main_table(latest_engine_runs(rows), {("M", "q5")}, unstable)
    assert line["cells"]["athena/silver_day"]["marks"] == ["무효", "불안정"]


def test_pair_table_pg_default_and_network_share():
    rows = [
        row("postgres", "q1", "warm", 22.4, pg_layout="heap"),
        row("postgres", "q1", "warm", 16.8, pg_layout="heap", pg_settings_id="default"),
        row("duckdb", "q1", "warm", 3.0),
        row("duckdb", "q1", "warm", 4.0, data_location_id="s3"),
    ]
    runs = latest_engine_runs(rows)
    [pg] = pair_table(
        runs,
        [("postgres/silver_day/heap", "postgres/silver_day/heap/default")],
        "postgres",
    )
    assert pg["ratio"] == pytest.approx(0.75)
    assert pg["verdict"] == "변형이 빠름"
    [s3] = pair_table(runs, [("duckdb/silver_day", "duckdb/silver_day/s3")], "duckdb")
    assert network_share(s3["base"]["median"], s3["other"]["median"]) == pytest.approx(
        0.25
    )
    assert network_share(3.0, 2.0) == 0.0  # S3가 더 빠르면 네트워크 몫 0
    assert network_share(3.0, 0.0) is None


def test_pg_load_summary_latest_per_target():
    records = [
        {
            "scale": "M",
            "pg_layout": "index",
            "step": "index",
            "table": "silver_events",
            "index": "brin",
            "create_seconds": 9.0,
            "measured_at": "1",
        },
        {
            "scale": "M",
            "pg_layout": "index",
            "step": "index",
            "table": "silver_events",
            "index": "brin",
            "create_seconds": 2.6,
            "measured_at": "2",
        },
        {
            "scale": "M",
            "pg_layout": "index",
            "step": "index",
            "table": "silver_events",
            "index": "btree",
            "create_seconds": 20.7,
            "measured_at": "1",
        },
    ]
    summary = pg_load_summary(records)
    assert [(r["index"], r["create_seconds"]) for r in summary] == [
        ("brin", 2.6),
        ("btree", 20.7),
    ]


ASSUMPTIONS = {
    "ec2_hourly_usd": 0.2,
    "ebs_gb": 73,
    "ebs_gb_month_usd": 0.1,
    "hours_per_month": 730,
}


def test_ec2_fixed_hourly_adds_disk():
    assert ec2_fixed_hourly(ASSUMPTIONS) == pytest.approx(0.21)


def test_breakeven_uses_warm_athena_cost_and_engine_capacity():
    def c(median, cost, marks=()):
        return {"median": median, "cost_usd": cost, "marks": list(marks)}

    lines = [
        {
            "scale": "M",
            "query": "q1",
            "mode": "warm",
            "cells": {
                "athena/silver_day": c(5.0, 0.001),
                "duckdb/silver_day": c(2.0, 0.0001, ["불안정"]),
                "postgres/silver_day/heap": c(36.0, 0.002),
            },
        },
        {"scale": "M", "query": "q1", "mode": "cold", "cells": {}},  # 콜드는 건너뜀
        {  # Athena 칸이 없으면 비교할 수 없다
            "scale": "M",
            "query": "q2",
            "mode": "warm",
            "cells": {"duckdb/silver_day": c(1.0, 0.0)},
        },
    ]
    got = breakeven_table(lines, ASSUMPTIONS)
    assert [g["run"] for g in got] == ["duckdb/silver_day", "postgres/silver_day/heap"]
    duck, pg = got
    assert duck["breakeven_per_hour"] == pytest.approx(210)  # 0.21 / 0.001
    assert duck["capacity_per_hour"] == pytest.approx(1800)  # 3600 / 2
    assert duck["reachable"] and duck["marks"] == ["불안정"]
    assert pg["capacity_per_hour"] == pytest.approx(100)  # 3600 / 36 < 210
    assert not pg["reachable"]


def test_over_limit_cell_is_shown_but_not_compared():
    over = row("postgres", "q1", "cold", 0, scale="L", pg_layout="index")
    del over["client_seconds"]
    over.update(timed_out=True, query_limit_seconds=600)
    finished = row("postgres", "q1", "cold", 500.0, scale="L", pg_layout="index")
    duckdb = row("duckdb", "q1", "cold", 12.0, scale="L")
    runs = latest_engine_runs(engine_rows([finished, over, duckdb], since=None))
    [line] = main_table(runs, set(), {("postgres/silver_day/index", "L", "q1", "cold")})
    assert set(line["cells"]) == {"duckdb/silver_day"}
    assert line_cell_text(line, "postgres/silver_day/index") == "10분 초과 **불안정**"
    assert line_cell_text(line, "postgres/silver_day/heap") == "-"
