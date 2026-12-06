"""방향 확정 판정 테스트 (ADR-032, 결과 파일 없음).

한 회차라도 방향이 다르거나 차이가 30%에 못 미치면 확정하면 안 된다.
확정을 잘못 붙이면 회차 흔들림 안의 차이를 결론으로 쓰게 된다.
"""

from direction import (
    add_engine_marks,
    add_layout_marks,
    confirmed,
    engine_directions,
    layout_directions,
)


def row(engine, layout, query, mode, seconds, run_id, scale="S"):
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
    }


def e5_round(run_id, silver, bronze):
    """한 회차의 E5 칸 (DuckDB S 콜드): silver Q4와 bronze Q4."""
    return [
        row("duckdb", "silver_day", "q4_label_usage", "cold", silver, run_id),
        row("duckdb", "bronze_day", "q4_label_usage", "cold", bronze, run_id),
    ]


def test_confirmed_needs_every_round_on_the_same_side():
    assert confirmed([3.0, 3.2, 2.9]) == "느림"
    assert confirmed([0.5, 0.6, 0.7]) == "빠름"
    assert confirmed([3.0, 1.2, 3.1]) is None  # 한 회차가 30%에 못 미침
    assert confirmed([3.0, 0.5, 3.1]) is None  # 한 회차가 반대 방향
    assert confirmed([1.3, 1.31]) == "느림"  # 경계 1.3은 포함


def test_layout_directions_marks_only_unstable_lines():
    rounds = [e5_round("r1", 0.1, 4.0), e5_round("r2", 0.1, 5.0)]
    directions = layout_directions(rounds)
    assert [v["direction"] for v in directions.values()] == ["느림"]

    unstable = {"marks": ["불안정"], "verdict": "변형이 느림"}
    stable = {"marks": [], "verdict": "변형이 느림"}
    key_fields = {
        "experiment": "E5",
        "engine": "duckdb",
        "scale": "S",
        "mode": "cold",
        "base": {"layout": "silver_day", "query": "q4_label_usage"},
        "variant": {"layout": "bronze_day", "query": "q4_label_usage"},
    }
    lines = [{**key_fields, **unstable}, {**key_fields, **stable}]
    add_layout_marks(lines, directions)
    assert lines[0]["marks"] == ["불안정", "방향 확정 40.00~50.00×"]
    assert lines[1]["marks"] == []  # 불안정이 아니면 표시를 더하지 않는다


def test_layout_directions_skip_cells_missing_in_a_round():
    rounds = [e5_round("r1", 0.1, 4.0), e5_round("r2", 0.1, 5.0)[:1]]
    assert layout_directions(rounds) == {}


def engine_round(run_id, duckdb, athena):
    return [
        {**row("duckdb", "silver_day", "q1", "warm", duckdb, run_id)},
        {**row("athena", "silver_day", "q1", "warm", athena, run_id)},
    ]


def test_engine_directions_need_same_fastest_and_gap():
    clear = engine_directions(
        [engine_round("r1", 1.0, 3.0), engine_round("r2", 1.0, 2.0)]
    )
    assert clear[("S", "q1", "warm")]["fastest"] == "duckdb/silver_day"

    close = engine_directions(
        [engine_round("r1", 1.0, 3.0), engine_round("r2", 1.0, 1.2)]
    )
    assert close[("S", "q1", "warm")]["fastest"] is None  # 한 회차 격차 1.2배

    swapped = engine_directions(
        [engine_round("r1", 1.0, 3.0), engine_round("r2", 3.0, 1.0)]
    )
    assert swapped[("S", "q1", "warm")]["fastest"] is None  # 가장 빠른 엔진이 바뀜

    lines = [
        {"scale": "S", "query": "q1", "mode": "warm", "fastest": "duckdb/silver_day"}
    ]
    add_engine_marks(lines, clear)
    assert lines[0]["fastest_note"] == "방향 확정 2.00~3.00×"
