"""5단계 레이아웃 리포트 계산 테스트 (결과 파일 없음).

판정이 틀리면 측정 오차 안의 차이를 결론으로 쓰게 되고(ADR-030 결정 2),
무효·불안정 표시가 빠지면 믿을 수 없는 칸으로 결론을 내게 된다.
"""

import check_consistency
import check_repro
import pytest
from layout_calc import (
    THRESHOLDS,
    compare,
    experiment_rows,
    file_structure_summary,
    invalid_marks,
    latest_runs,
    measurement_rows,
    profile_summary,
    run_label,
    unstable_marks,
    verdicts_between,
)
from layout_experiments import EXPERIMENTS


def row(engine, layout, query, mode, seconds, run_id="r2", scale="M", **extra):
    return {
        "official": True,
        "engine": engine,
        "layout_id": layout,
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


def test_thresholds_and_run_label_match_existing_checks():
    assert THRESHOLDS == check_repro.THRESHOLDS
    sample = {"engine": "postgres", "layout_id": "silver_day", "pg_layout": "heap"}
    assert run_label(sample) == check_consistency.run_label(sample)


@pytest.mark.parametrize(
    ("engine", "base", "variant", "verdict"),
    [
        ("duckdb", 1.00, 1.04, "차이 없음"),  # 4% < 5%
        ("duckdb", 0.10, 0.14, "차이 없음"),  # 0.04초 < 0.05초 (짧은 쿼리)
        ("duckdb", 1.00, 0.50, "변형이 빠름"),
        ("duckdb", 1.00, 2.00, "변형이 느림"),
        ("athena", 4.00, 4.40, "차이 없음"),  # 0.4초 < 0.5초
        ("athena", 10.0, 1.70, "변형이 빠름"),
    ],
)
def test_compare(engine, base, variant, verdict):
    assert compare(engine, base, variant)["verdict"] == verdict


def test_measurement_rows_keeps_official_timed_rows_since():
    rows = [
        row("duckdb", "silver_day", "q5_one_day", "cold", 1.0, run_id="r1"),
        row("duckdb", "silver_day", "q5_one_day", "cold", 1.0, run_id="r2"),
        {**row("duckdb", "silver_day", "q5_one_day", "cold", 1.0), "official": False},
        {
            "official": True,
            "engine": "postgres",
            "run_id": "r2",
        },  # 적재 기록 (시간 칸 없음)
    ]
    assert len(measurement_rows(rows, since=None)) == 2
    assert [r["run_id"] for r in measurement_rows(rows, since="r2")] == ["r2"]


def test_measurement_rows_until_drops_that_run_and_later():
    rows = [
        row("duckdb", "silver_day", "q5_one_day", "cold", 1.0, run_id="r1"),
        row("duckdb", "silver_day", "q5_one_day", "cold", 1.0, run_id="r2"),
        row("duckdb", "silver_day", "q5_one_day", "cold", 1.0, run_id="r3"),
    ]
    picked = measurement_rows(rows, since=None, until="r3")
    assert [r["run_id"] for r in picked] == ["r1", "r2"]


def test_latest_runs_picks_newest_run_per_engine_layout_scale():
    rows = [
        row("duckdb", "silver_day", "q5_one_day", "cold", 9.0, run_id="r1"),
        row("duckdb", "silver_day", "q5_one_day", "cold", 1.0, run_id="r2"),
    ]
    runs = latest_runs(rows)
    assert [r["client_seconds"] for r in runs[("duckdb", "silver_day", "M")]] == [1.0]


def test_experiment_rows_pairs_base_and_variant_with_marks():
    rows = [
        row("duckdb", "silver_day", "q5_one_day", "cold", s) for s in (1.0, 1.1, 0.9)
    ] + [
        row("duckdb", "silver_nopart", "q5_one_day", "cold", s) for s in (3.0, 3.2, 2.8)
    ]
    runs = latest_runs(rows)
    invalid = {("M", "q5_one_day")}
    unstable = {("duckdb/silver_nopart", "M", "q5_one_day", "cold")}
    lines = experiment_rows(runs, invalid, unstable)
    assert len(lines) == 1  # E1 DuckDB M cold만 (웜·Athena 측정 없음)
    line = lines[0]
    assert line["experiment"] == "E1"
    assert line["base"]["median"] == 1.0 and line["variant"]["median"] == 3.0
    assert line["ratio"] == pytest.approx(3.0)
    assert line["verdict"] == "변형이 느림"
    assert line["marks"] == ["무효", "불안정"]


def test_e4_compares_two_queries_on_same_layout():
    rows = [
        row("athena", "silver_day", "q7a_all_columns", "warm", 9.0, bytes_scanned=795)
    ]
    rows += [
        row("athena", "silver_day", "q7b_two_columns", "warm", 1.5, bytes_scanned=96)
    ]
    lines = experiment_rows(latest_runs(rows), set(), set())
    assert [(line["experiment"], line["verdict"]) for line in lines] == [
        ("E4", "변형이 빠름")
    ]
    assert lines[0]["variant"]["bytes_scanned"] == 96


def test_marks_use_latest_judgement():
    consistency = [
        {"scale": "M", "query": "q1", "status": "mismatch", "checked_at": "1"},
        {"scale": "M", "query": "q1", "status": "match", "checked_at": "2"},
    ]
    assert invalid_marks(consistency) == set()
    repro = [
        {
            "run": "a",
            "scale": "M",
            "query": "q1",
            "mode": "cold",
            "passed": False,
            "checked_at": "1",
        }
    ]
    assert unstable_marks(repro) == {("a", "M", "q1", "cold")}


def test_file_structure_and_profile_summaries():
    files = [
        {
            "layout_id": "silver_hourly",
            "scale": "S",
            "table": "silver_events",
            "inspected_at": "t",
            "files": [
                {"file_bytes": 10, "row_groups": [{"row_count": 5}]},
                {"file_bytes": 20, "row_groups": [{"row_count": 7}, {"row_count": 3}]},
            ],
        }
    ]
    [summary] = file_structure_summary(files)
    assert (summary["files"], summary["row_groups"], summary["bytes"]) == (2, 3, 30)
    assert (summary["min_rows_per_row_group"], summary["max_rows_per_row_group"]) == (
        3,
        7,
    )

    profiles = [
        {
            "layout_id": "silver_day",
            "scale": "S",
            "query": "q5_one_day",
            "profiled_at": "t",
            "scans": [
                {
                    "extra_info": {"Total Files Read": "1"},
                    "operator_cardinality": 100,
                    "operator_rows_scanned": 1800,
                },
                {"extra_info": {}, "operator_cardinality": 5},
            ],
        }
    ]
    [p] = profile_summary(profiles)
    # 읽은 행(operator_rows_scanned)은 iceberg_scan에서 18배로 나와 쓰지 않는다
    assert (p["scans"], p["files_read"], p["rows_out"]) == (2, 1, 105)


def test_layout_experiments_ignore_s3_direct_reads():
    local = row("duckdb", "silver_day", "q5_one_day", "cold", 1.0, run_id="r1")
    s3 = {
        **row("duckdb", "silver_day", "q5_one_day", "cold", 9.0, run_id="r2"),
        "data_location_id": "s3",
    }
    picked = measurement_rows([local, s3], since=None)
    assert [r["client_seconds"] for r in picked] == [1.0]
    assert run_label(s3) == check_consistency.run_label(s3) == "duckdb/silver_day/s3"


def test_verdicts_between_keeps_sessions_apart():
    first = {"checked_at": "2026-12-06T05:04:18.123456+00:00"}
    second = {"checked_at": "2026-12-28T09:00:00+00:00"}
    split = "20261220T000000Z"
    assert verdicts_between([first, second], None, split) == [first]
    assert verdicts_between([first, second], split, None) == [second]


def test_second_round_pairs_change_one_thing_at_a_time():
    layouts = {
        e["id"]: {(base[0], variant[0]) for base, variant in e["pairs"]}
        for e in EXPERIMENTS
    }
    assert layouts["E2a"] == {("silver_day", "silver_day_rg24")}
    assert layouts["E2b"] == {("silver_day_rg24", "silver_hourly")}
    assert layouts["E3"] == {("silver_day_rg24", "silver_day_sorted")}
