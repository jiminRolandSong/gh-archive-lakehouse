"""5단계 레이아웃 실험 리포트의 계산 (layout_report.py가 쓴다, CLAUDE.md §5-8·9, ADR-030·031).

결과 파일(bench/results/*.jsonl)의 정식 측정 행에서 실험별 "기준 vs 변형" 칸을 만들고 판정한다.
- 실험 정의(EXPERIMENTS)는 데이터 표다: 기준 (레이아웃, 쿼리)와 변형 (레이아웃, 쿼리)의 쌍.
  E1·E2·E5는 같은 쿼리·다른 레이아웃, E4는 같은 레이아웃·다른 쿼리(Q7a 모든 칸 vs Q7b 두 칸).
- 같은 (엔진, 레이아웃, 규모)의 실행이 여러 개면 가장 최근 실행을 쓴다 (--since·--until로 회차를 좁힌다).
- 판정: 두 중앙값의 차이가 그 엔진의 재현성 임계값 안이면 "차이 없음" (ADR-030 결정 2, check_repro와 같은 식).
- 표시: 정합성 판정(consistency_*)이 mismatch·unstable이면 "무효", 재현성 판정(repro_*)이 실패면 "불안정".
파일을 읽는 일 말고는 모두 순수 함수라 결과 파일 없이 테스트한다.
"""

import json
import statistics
from pathlib import Path

# ADR-028 결정 2: 엔진 → (허용 편차, 짧은 쿼리 예외 초). bench/check_repro.py의 THRESHOLDS와 같다 (테스트가 확인).
THRESHOLDS = {"duckdb": (0.05, 0.05), "postgres": (0.05, 0.05), "athena": (0.15, 0.5)}
MODES = ["cold", "warm"]

# 5단계 1차 실험 (ADR-013·031). 기준은 모두 silver_day.
EXPERIMENTS = [
    {
        "id": "E1",
        "title": "파티션 있음 vs 없음 (Q5 특정 하루)",
        "engines": ["duckdb", "athena"],
        "pairs": [(("silver_day", "q5_one_day"), ("silver_nopart", "q5_one_day"))],
    },
    {
        "id": "E2",
        "title": "파티션당 파일 1개 vs 1시간마다 쓴 작은 파일 (Q1~Q3)",
        "engines": ["duckdb"],
        "pairs": [
            (("silver_day", q), ("silver_hourly", q))
            for q in [
                "q1_trending_repos",
                "q2_contributor_retention",
                "q3_language_trends",
            ]
        ],
    },
    {
        "id": "E4",
        "title": "모든 칸 vs 두 칸 (Q7a vs Q7b, 같은 테이블)",
        "engines": ["duckdb", "athena"],
        "pairs": [
            (("silver_day", "q7a_all_columns"), ("silver_day", "q7b_two_columns"))
        ],
    },
    {
        "id": "E5",
        "title": "silver 타입 칸 vs bronze JSON 파싱 (Q4 라벨)",
        "engines": ["duckdb"],
        "pairs": [(("silver_day", "q4_label_usage"), ("bronze_day", "q4_label_usage"))],
    },
]


# ---------- 결과 행 ----------


def run_label(row: dict) -> str:
    """check_consistency.run_label과 같다: 엔진/레이아웃[/PG 레이아웃][/s3] (테스트가 확인)."""
    parts = [row["engine"]]
    if row.get("layout_id") and row["layout_id"] != row["engine"]:
        parts.append(row["layout_id"])
    if row.get("pg_layout"):
        parts.append(row["pg_layout"])
    if (
        row.get("data_location_id") == "s3"
    ):  # DuckDB S3 직접 읽기 (ADR-011)는 다른 실행으로 센다
        parts.append("s3")
    return "/".join(parts)


def measurement_rows(
    rows: list[dict], since: str | None, until: str | None = None
) -> list[dict]:
    """정식 측정 행만 (official, 시간 칸 있음, 로컬 사본).

    since가 있으면 그 run_id 이후만, until이 있으면 그 run_id 전까지만 (until은 빠진다).
    """
    picked = []
    for row in rows:
        if not row.get("official") or "client_seconds" not in row or "mode" not in row:
            continue
        if (
            row.get("data_location_id") == "s3"
        ):  # 레이아웃 실험은 로컬 사본만 (S3 비교는 6단계)
            continue
        if since and row["run_id"] < since:
            continue
        if until and row["run_id"] >= until:
            continue
        picked.append(row)
    return picked


def latest_runs(rows: list[dict]) -> dict:
    """(엔진, 레이아웃, 규모) → 가장 최근 run_id의 행들."""
    latest = {}
    for row in rows:
        key = (row["engine"], row["layout_id"], row["scale"].upper())
        if key not in latest or row["run_id"] > latest[key][0]:
            latest[key] = (row["run_id"], [])
    for row in rows:
        key = (row["engine"], row["layout_id"], row["scale"].upper())
        if row["run_id"] == latest[key][0]:
            latest[key][1].append(row)
    return {key: value[1] for key, value in latest.items()}


def cell(run_rows: list[dict], query: str, mode: str) -> dict | None:
    """한 실행·쿼리·모드의 대표값. 행이 없으면 None."""
    picked = [r for r in run_rows if r["query"] == query and r["mode"] == mode]
    if not picked:
        return None
    seconds = [r["client_seconds"] for r in picked]
    result = {
        "run_id": picked[0]["run_id"],
        "n": len(seconds),
        "median": statistics.median(seconds),
        "min": min(seconds),
        "max": max(seconds),
        "cost_usd": statistics.median(r["cost_usd"] for r in picked),
        "answers": sorted({(r["result_rows"], r["result_hash"]) for r in picked}),
    }
    if "bytes_scanned" in picked[0]:
        result["bytes_scanned"] = statistics.median(r["bytes_scanned"] for r in picked)
    return result


# ---------- 판정 ----------


def compare(engine: str, base: float, variant: float) -> dict:
    """기준·변형 중앙값 비교. 차이가 임계값 안이면 차이 없음 (ADR-030 결정 2)."""
    tolerance, floor = THRESHOLDS[engine]
    diff = abs(variant - base)
    mean = (base + variant) / 2
    relative = diff / mean if mean else 0.0
    ratio = variant / base if base else None
    if relative <= tolerance or diff <= floor:
        verdict = "차이 없음"
    elif variant < base:
        verdict = "변형이 빠름"
    else:
        verdict = "변형이 느림"
    return {"ratio": ratio, "relative_diff": relative, "verdict": verdict}


def latest_by(records: list[dict], key_fields: tuple, time_field: str) -> dict:
    """판정 기록에서 key_fields별 가장 최근 기록."""
    latest = {}
    for record in records:
        key = tuple(record[f] for f in key_fields)
        if key not in latest or record[time_field] > latest[key][time_field]:
            latest[key] = record
    return latest


def invalid_marks(consistency: list[dict]) -> set:
    """가장 최근 정합성 판정이 mismatch·unstable인 (규모, 쿼리)."""
    latest = latest_by(consistency, ("scale", "query"), "checked_at")
    return {key for key, r in latest.items() if r["status"] in ("mismatch", "unstable")}


def unstable_marks(repro: list[dict]) -> set:
    """가장 최근 재현성 판정이 실패인 (실행 이름, 규모, 쿼리, 모드)."""
    latest = latest_by(repro, ("run", "scale", "query", "mode"), "checked_at")
    return {key for key, r in latest.items() if not r["passed"]}


def experiment_rows(runs: dict, invalid: set, unstable: set) -> list[dict]:
    """실험 × 엔진 × 규모 × 쌍 × 모드마다 표의 한 줄. 기준·변형이 모두 있는 칸만."""
    lines = []
    scales = sorted({scale for (_, _, scale) in runs}, key=["XS", "S", "M", "L"].index)
    for experiment in EXPERIMENTS:
        for engine in experiment["engines"]:
            for scale in scales:
                for (base_layout, base_q), (var_layout, var_q) in experiment["pairs"]:
                    base_run = runs.get((engine, base_layout, scale))
                    var_run = runs.get((engine, var_layout, scale))
                    if not base_run or not var_run:
                        continue
                    for mode in MODES:
                        base = cell(base_run, base_q, mode)
                        variant = cell(var_run, var_q, mode)
                        if not base or not variant:
                            continue
                        marks = []
                        if (scale, base_q) in invalid or (scale, var_q) in invalid:
                            marks.append("무효")
                        if (
                            f"{engine}/{base_layout}",
                            scale,
                            base_q,
                            mode,
                        ) in unstable or (
                            f"{engine}/{var_layout}",
                            scale,
                            var_q,
                            mode,
                        ) in unstable:
                            marks.append("불안정")
                        lines.append(
                            {
                                "experiment": experiment["id"],
                                "engine": engine,
                                "scale": scale,
                                "mode": mode,
                                "base": {
                                    "layout": base_layout,
                                    "query": base_q,
                                    **base,
                                },
                                "variant": {
                                    "layout": var_layout,
                                    "query": var_q,
                                    **variant,
                                },
                                **compare(engine, base["median"], variant["median"]),
                                "marks": marks,
                            }
                        )
    return lines


# ---------- 근거 기록 ----------


def file_structure_summary(records: list[dict]) -> list[dict]:
    """files_* 기록 → (레이아웃, 규모, 테이블)별 가장 최근: 파일·행 그룹 수, 바이트, 행 그룹 행 수 범위."""
    latest = latest_by(records, ("layout_id", "scale", "table"), "inspected_at")
    summary = []
    for (layout, scale, table), r in sorted(latest.items()):
        row_groups = [rg for f in r["files"] for rg in f["row_groups"]]
        summary.append(
            {
                "layout": layout,
                "scale": scale,
                "table": table,
                "files": len(r["files"]),
                "row_groups": len(row_groups),
                "bytes": sum(f["file_bytes"] for f in r["files"]),
                "min_rows_per_row_group": min(rg["row_count"] for rg in row_groups),
                "max_rows_per_row_group": max(rg["row_count"] for rg in row_groups),
            }
        )
    return summary


def profile_summary(records: list[dict]) -> list[dict]:
    """explain_duckdb_* 기록 → (레이아웃, 규모, 쿼리)별 가장 최근: 읽은 파일 수, 스캔이 내보낸 행 (스캔 연산자 합).

    operator_rows_scanned는 쓰지 않는다: DuckDB 1.5.5 iceberg_scan에서 실제의 18배로 나온다 (duckdb_profile.py).
    """
    latest = latest_by(records, ("layout_id", "scale", "query"), "profiled_at")
    summary = []
    for (layout, scale, query), r in sorted(latest.items()):
        files_read = [
            s.get("extra_info", {}).get("Total Files Read") for s in r["scans"]
        ]
        summary.append(
            {
                "layout": layout,
                "scale": scale,
                "query": query,
                "scans": len(r["scans"]),
                "files_read": sum(int(f) for f in files_read if f is not None)
                if any(f is not None for f in files_read)
                else None,
                "rows_out": sum(s.get("operator_cardinality", 0) for s in r["scans"]),
            }
        )
    return summary


def read_jsonl(paths: list[Path]) -> list[dict]:
    rows = []
    for path in paths:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                rows.append(json.loads(line))
    return rows
