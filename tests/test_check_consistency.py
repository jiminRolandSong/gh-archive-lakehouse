"""정합성 검사 판정 테스트.

판정이 틀리면 다른 답을 낸 측정이 유효로 남거나(CLAUDE.md §5-7), 같은 답이 무효로 버려진다.
"""

from check_consistency import group_runs, run_label, verdict


def row(engine, run_id, rows, digest, scale="S", query="q1", **extra):
    return {
        "engine": engine,
        "layout_id": "silver_day",
        "run_id": run_id,
        "scale": scale,
        "query": query,
        "result_rows": rows,
        "result_hash": digest,
        "_file": f"{engine}_{run_id}.jsonl",
        **extra,
    }


def statuses(rows):
    return {key: verdict(runs) for key, runs in group_runs(rows).items()}


def test_same_answer_across_engines_matches():
    rows = [
        row("duckdb", "1", 10, "a"),
        row("duckdb", "1", 10, "a"),
        row("athena", "2", 10, "a"),
    ]
    assert statuses(rows) == {("S", "q1"): "match"}


def test_different_answer_across_engines_is_mismatch():
    rows = [row("duckdb", "1", 10, "a"), row("athena", "2", 10, "b")]
    assert statuses(rows) == {("S", "q1"): "mismatch"}


def test_different_answer_within_one_run_is_unstable():
    rows = [
        row("duckdb", "1", 10, "a"),
        row("duckdb", "1", 10, "b"),
        row("athena", "2", 10, "a"),
    ]
    assert statuses(rows) == {("S", "q1"): "unstable"}


def test_one_run_alone_is_single():
    assert statuses([row("duckdb", "1", 10, "a")]) == {("S", "q1"): "single"}


def test_scales_and_queries_are_compared_separately():
    rows = [
        row("duckdb", "1", 10, "a", scale="S"),
        row("athena", "2", 99, "z", scale="m"),
    ]
    assert statuses(rows) == {("S", "q1"): "single", ("M", "q1"): "single"}


def test_run_label_includes_pg_layout_and_skips_repeated_engine_name():
    assert (
        run_label(row("postgres", "1", 1, "a", pg_layout="index"))
        == "postgres/silver_day/index"
    )
    snowflake = {"engine": "snowflake_native", "layout_id": "snowflake_native"}
    assert run_label(snowflake) == "snowflake_native"


def test_run_label_marks_duckdb_s3_direct_read():
    # ADR-011 "로컬 vs S3": 같은 엔진·레이아웃이라도 S3 직접 읽기는 다른 실행으로 보인다
    local = {"engine": "duckdb", "layout_id": "silver_day", "data_location_id": "local"}
    s3 = {**local, "data_location_id": "s3"}
    assert run_label(local) == "duckdb/silver_day"
    assert run_label(s3) == "duckdb/silver_day/s3"


def test_read_result_rows_skips_profile_and_structure_records(tmp_path):
    # 2026-12-06 EC2: explain_duckdb_* 행(결과 해시·쿼리는 있고 엔진·시간이 없음) 때문에 KeyError로 멈췄다
    import json

    from check_consistency import read_result_rows

    measured = {
        "engine": "duckdb",
        "layout_id": "silver_day",
        "scale": "S",
        "query": "q1",
        "client_seconds": 1.0,
        "result_rows": 1,
        "result_hash": "h",
        "run_id": "r",
    }
    profile = {
        "kind": "duckdb_profile",
        "layout_id": "silver_day",
        "scale": "S",
        "query": "q1",
        "result_rows": 1,
        "result_hash": "h",
    }
    structure = {"kind": "file_structure", "layout_id": "silver_day", "scale": "S"}
    for name, row in [
        ("duckdb_a.jsonl", measured),
        ("explain_duckdb_a.jsonl", profile),
        ("files_a.jsonl", structure),
    ]:
        (tmp_path / name).write_text(json.dumps(row) + "\n", encoding="utf-8")
    rows = read_result_rows([tmp_path])
    assert [r["_file"] for r in rows] == ["duckdb_a.jsonl"]
