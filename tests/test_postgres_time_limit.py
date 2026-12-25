"""PostgreSQL 실행 제한 테스트 (DB 없음, ADR-033 결정 8).

제한을 넘은 칸에 시간 칸이 남으면 중앙값과 정합성 판정에 섞인다.
남은 반복을 건너뛰지 않으면 쿼리 하나가 회차마다 100분 넘게 걸릴 수 있다.
"""

import json

import postgres_engine
from check_consistency import is_measurement_row

CONFIG = {
    "service": "postgresql",
    "ec2_hourly_usd": 0.2,
    "cold_repeats": 3,
    "warm_repeats": 3,
    "warm_warmup": 1,
    "query_limit_seconds": 600,
}
OK = {"client_seconds": 1.0, "result_rows": 1, "result_hash": "h"}


def run_measure(monkeypatch, tmp_path, slow_modes):
    """slow_modes에 든 모드에서만 slow 쿼리가 제한을 넘는 가짜 서버로 measure를 돌린다."""
    state = {"mode": "warm"}
    calls = []

    def fake_cold(service, schema):
        state["mode"] = "cold"
        return True

    def fake_run(schema, sql_text, limit_seconds):
        mode, state["mode"] = state["mode"], "warm"
        calls.append((sql_text, mode))
        return None if sql_text == "slow" and mode in slow_modes else dict(OK)

    monkeypatch.setattr(postgres_engine, "make_cold", fake_cold)
    monkeypatch.setattr(postgres_engine, "run_query", fake_run)
    out = tmp_path / "out.jsonl"
    sqls = {"slow": "slow", "fast": "fast"}
    rows = postgres_engine.measure(
        CONFIG, "s", sqls, {"official": False, "engine": "postgres"}, out, seed=1
    )
    written = [json.loads(line) for line in out.read_text().splitlines()]
    return rows, written, calls


def test_over_limit_is_recorded_once_and_not_as_a_measurement(monkeypatch, tmp_path):
    rows, written, calls = run_measure(monkeypatch, tmp_path, {"cold", "warm"})
    over = [r for r in written if r.get("timed_out")]
    assert [(r["query"], r["mode"]) for r in over] == [
        ("slow", "cold"),
        ("slow", "warm"),
    ]
    assert not any(is_measurement_row(r) for r in over)
    assert calls.count(("slow", "cold")) == 1
    assert calls.count(("slow", "warm")) == 1  # 웜업 한 번에서 멈춘다
    assert {r["query"] for r in rows} == {"fast"}


def test_cold_over_limit_still_measures_warm(monkeypatch, tmp_path):
    rows, _, _ = run_measure(monkeypatch, tmp_path, {"cold"})
    assert [r["mode"] for r in rows if r["query"] == "slow"] == ["warm"] * 3
