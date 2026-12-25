"""6단계 엔진 비교 리포트의 계산 (engine_report.py가 쓴다, CLAUDE.md §5-8·9·13, ADR-011·028·030).

테이블은 silver_day로 고정하고 엔진만 바꾼 측정을 실행 이름별로 모은다.
- 실행 이름 = run_label (엔진/레이아웃[/PG 레이아웃][/s3]) + PG 기본값이면 "/default".
  PG 힙·인덱스, ADR-028 설정·기본값, DuckDB 로컬·S3가 모두 같은 레이아웃(silver_day)이라 이름으로 나눈다.
- 같은 (실행 이름, 규모)의 실행이 여러 개면 가장 최근 실행 (5단계 리포트와 같은 규칙).
- 칸 계산·판정·무효/불안정 표시는 layout_calc의 함수를 그대로 쓴다.
- 표 다섯 가지: 주 엔진 비교, Snowflake 기준값(이전 구조, 따로), PG 기본값 vs ADR-028 설정, DuckDB 로컬 vs S3,
  손익분기(상시 EC2 vs Athena, 가정은 bench/config/breakeven.toml).
"""

from layout_calc import cell, compare, latest_by, run_label

# 주 엔진 비교에 나오는 실행 (ADR-008·028): DuckDB 로컬 사본, Athena, PG 힙·인덱스 (ADR-028 설정)
MAIN_RUNS = [
    "duckdb/silver_day",
    "athena/silver_day",
    "postgres/silver_day/heap",
    "postgres/silver_day/index",
]
SNOWFLAKE_RUN = "snowflake_native"
# 따로 보는 비교 (기준, 비교): PG 기본값 vs ADR-028 설정 (ADR-030 결정 3), DuckDB 로컬 vs S3 (ADR-011)
PG_PAIRS = [
    ("postgres/silver_day/heap", "postgres/silver_day/heap/default"),
    ("postgres/silver_day/index", "postgres/silver_day/index/default"),
]
S3_PAIRS = [("duckdb/silver_day", "duckdb/silver_day/s3")]
SCALE_ORDER = ["XS", "S", "M", "L"]


def engine_run_name(row: dict) -> str:
    """실행 이름. PG 기본값 설정 측정은 "/default"를 붙여 ADR-028 설정 측정과 나눈다 (ADR-030 결정 3)."""
    name = run_label(row)
    if row.get("pg_settings_id") == "default":
        name += "/default"
    return name


def engine_rows(
    rows: list[dict], since: str | None, until: str | None = None
) -> list[dict]:
    """시간 측정 행과 실행 제한 초과 행만: 정식 측정(EC2) + Snowflake 기준값(보관 결과, official 칸 없음). 레이아웃은 silver_day만."""
    picked = []
    for row in rows:
        has_time = "client_seconds" in row or row.get("timed_out")
        if not has_time or "mode" not in row:
            continue
        is_snowflake = row.get("engine") == "snowflake_native"
        if not is_snowflake and not row.get("official"):
            continue
        if not is_snowflake and row.get("layout_id") != "silver_day":
            continue
        if since and not is_snowflake and row["run_id"] < since:
            continue
        if until and not is_snowflake and row["run_id"] >= until:
            continue
        picked.append(row)
    return picked


def latest_engine_runs(rows: list[dict]) -> dict:
    """(실행 이름, 규모) → 가장 최근 run_id의 행들."""
    newest = {}
    for row in rows:
        key = (engine_run_name(row), row["scale"].upper())
        newest[key] = max(newest.get(key, ""), row["run_id"])
    runs = {}
    for row in rows:
        key = (engine_run_name(row), row["scale"].upper())
        if row["run_id"] == newest[key]:
            runs.setdefault(key, []).append(row)
    return runs


def queries_of(run_rows: list[dict]) -> list[str]:
    return sorted({r["query"] for r in run_rows})


def marks_for(
    name: str, scale: str, query: str, mode: str, invalid: set, unstable: set
) -> list[str]:
    """무효(정합성)·불안정(재현성) 표시. 불안정은 재현성 판정의 실행 이름(run_label)으로 찾는다."""
    marks = []
    if (scale, query) in invalid:
        marks.append("무효")
    if (name.removesuffix("/default"), scale, query, mode) in unstable:
        marks.append("불안정")
    return marks


def over_limit_cells(
    runs: dict, scale: str, query: str, mode: str, unstable: set
) -> dict:
    """실행 제한을 넘은 실행 이름 → 제한(초)과 표시. 시간이 없어 cells에는 들어가지 않는다 (ADR-033 결정 8)."""
    found = {}
    for name in MAIN_RUNS:
        for row in runs.get((name, scale), []):
            if (row["query"], row["mode"]) == (query, mode) and row.get("timed_out"):
                found[name] = {
                    "limit_seconds": row["query_limit_seconds"],
                    "marks": marks_for(name, scale, query, mode, set(), unstable),
                }
    return found


def main_table(runs: dict, invalid: set, unstable: set) -> list[dict]:
    """주 엔진 비교: 규모 × 쿼리 × 모드마다 MAIN_RUNS의 칸."""
    lines = []
    scales = sorted({s for (_, s) in runs}, key=SCALE_ORDER.index)
    for scale in scales:
        queries = sorted(
            {q for name in MAIN_RUNS for q in queries_of(runs.get((name, scale), []))}
        )
        for query in queries:
            for mode in ["cold", "warm"]:
                cells = {}
                for name in MAIN_RUNS:
                    found = cell(runs.get((name, scale), []), query, mode)
                    if found:
                        cells[name] = {
                            **found,
                            "marks": marks_for(
                                name, scale, query, mode, invalid, unstable
                            ),
                        }
                if cells:
                    fastest = min(cells, key=lambda n: cells[n]["median"])
                    lines.append(
                        {
                            "scale": scale,
                            "query": query,
                            "mode": mode,
                            "cells": cells,
                            "over_limit": over_limit_cells(
                                runs, scale, query, mode, unstable
                            ),
                            "fastest": fastest,
                        }
                    )
    return lines


def pair_table(runs: dict, pairs: list[tuple[str, str]], engine: str) -> list[dict]:
    """두 실행(기준, 비교)을 같은 규모·쿼리·모드끼리 비교: PG 기본값 vs ADR-028, DuckDB 로컬 vs S3."""
    lines = []
    for base_name, other_name in pairs:
        scales = sorted(
            {s for (n, s) in runs if n == other_name}, key=SCALE_ORDER.index
        )
        for scale in scales:
            base_run = runs.get((base_name, scale), [])
            other_run = runs.get((other_name, scale), [])
            for query in queries_of(other_run):
                for mode in ["cold", "warm"]:
                    base = cell(base_run, query, mode)
                    other = cell(other_run, query, mode)
                    if not base or not other:
                        continue
                    lines.append(
                        {
                            "base_run": base_name,
                            "other_run": other_name,
                            "scale": scale,
                            "query": query,
                            "mode": mode,
                            "base": base,
                            "other": other,
                            **compare(engine, base["median"], other["median"]),
                        }
                    )
    return lines


def network_share(local_seconds: float, s3_seconds: float) -> float | None:
    """S3 직접 읽기 시간 중 로컬 사본보다 더 걸린 몫 (ADR-011). S3가 더 빠르면 0."""
    if s3_seconds <= 0:
        return None
    return max(s3_seconds - local_seconds, 0.0) / s3_seconds


def conditions(runs: dict) -> list[dict]:
    """엔진별 조건 칸: 하드웨어, 데이터 위치, 엔진 버전, 비용 기준 (CLAUDE.md §5-11, 설계 §6단계)."""
    seen = {}
    for (name, _), rows in sorted(runs.items()):
        if name in seen:
            continue
        r = rows[0]
        if "price_per_tb_usd" in r:
            basis = f"스캔 TB × ${r['price_per_tb_usd']} (쿼리당 최소 10MB, {r.get('price_checked', '')})"
        elif "ec2_hourly_usd" in r:
            basis = f"EC2 시간당 ${r['ec2_hourly_usd']} × 실행 시간 ({r.get('ec2_price_checked', '')})"
        elif "credits_per_hour" in r:
            basis = f"{r['credits_per_hour']} 크레딧/시간 × ${r['credit_price_usd']} (60초 최소 과금)"
        else:
            basis = ""
        seen[name] = {
            "run": name,
            "engine_version": r.get("engine_version", ""),
            "hardware": r.get("hardware", ""),
            "data_location": r.get("data_location", ""),
            "cost_basis": basis,
        }
    return list(seen.values())


def pg_load_summary(records: list[dict]) -> list[dict]:
    """postgres_load_* → (PG 레이아웃, 단계, 테이블·인덱스)별 가장 최근: 적재 시간·크기, 인덱스 생성 시간·크기."""
    keyed = [{**r, "_what": r.get("index") or r["table"]} for r in records]
    latest = latest_by(keyed, ("scale", "pg_layout", "step", "_what"), "measured_at")
    return [latest[key] for key in sorted(latest)]


def ec2_fixed_hourly(assumptions: dict) -> float:
    """EC2를 계속 켜 둘 때 시간당 고정 비용: 인스턴스 + gp3 디스크 (bench/config/breakeven.toml)."""
    disk = (
        assumptions["ebs_gb"]
        * assumptions["ebs_gb_month_usd"]
        / assumptions["hours_per_month"]
    )
    return assumptions["ec2_hourly_usd"] + disk


def breakeven_table(lines: list[dict], assumptions: dict) -> list[dict]:
    """웜 칸마다: 한 시간에 쿼리를 몇 개 넘게 돌리면 상시 EC2(DuckDB·PG)가 Athena보다 싸지나.

    - 손익분기 = EC2 시간당 고정 비용 / Athena 쿼리당 비용 (Athena 비용은 스캔 바이트로 정해져 콜드·웜이 같다)
    - 처리 한도 = 3600 / 그 엔진의 웜 중앙값 (쿼리를 한 번에 하나씩 돌릴 때. 동시 실행은 재지 않았다)
    - 처리 한도가 손익분기보다 작으면 그 쿼리만 돌려서는 EC2 한 대로 손익분기에 닿지 못한다
    """
    hourly = ec2_fixed_hourly(assumptions)
    out = []
    for line in lines:
        if line["mode"] != "warm":
            continue
        athena = line["cells"].get("athena/silver_day")
        if not athena:
            continue
        for name in MAIN_RUNS:
            local = line["cells"].get(name)
            if name == "athena/silver_day" or not local:
                continue
            breakeven = hourly / athena["cost_usd"]
            capacity = 3600 / local["median"]
            out.append(
                {
                    "scale": line["scale"],
                    "query": line["query"],
                    "run": name,
                    "athena_cost_usd": athena["cost_usd"],
                    "breakeven_per_hour": breakeven,
                    "capacity_per_hour": capacity,
                    "reachable": capacity >= breakeven,
                    "marks": sorted(set(athena["marks"] + local["marks"])),
                }
            )
    return out
