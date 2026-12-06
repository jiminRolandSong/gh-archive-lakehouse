"""DuckDB 쿼리 프로파일 기록: 쿼리가 실제로 읽은 파일·행·바이트 (5단계, ADR-031 결정 3).

시간 측정(duckdb_engine.py)과 따로, 레이아웃·규모마다 쿼리를 한 번씩 프로파일링을 켜고 실행해서
DuckDB가 내는 프로파일(JSON)을 통째로 남기고, 스캔 연산자의 정보(읽은 파일, 건너뛴 파일, 읽은 행 등)를 뽑아 둔다.
E1(파티션)·E2(작은 파일)의 "왜"를 설명하는 근거다. 시간 측정 회차에는 영향을 주지 않는다.
- 프로파일링은 시간을 조금 늘리므로, 여기서 나온 latency는 측정값으로 쓰지 않는다 (참고용).
- 확인한 모양 (2026-12-06 노트북, DuckDB 1.5.5): 스캔 연산자 operator_name ICEBERG_SCAN, operator_type TABLE_SCAN,
  extra_info에 Total Files Read·Filename(s)·Filters(조건이 스캔으로 내려간 경우).
- 주의: iceberg_scan의 operator_rows_scanned는 실제 행 수의 정확히 18배로 나왔다 (silver_events S 3,927,554행 → 70,695,972,
  silver_pr_labels 4,542 → 81,756). read_parquet에서는 정확했다. 그래서 읽은 행은 근거로 쓰지 않고,
  스캔이 내보낸 행(operator_cardinality)과 읽은 파일 수를 쓴다. 프로파일 전체는 함께 남긴다.
- 파일 경로는 저장소 기준 상대 경로로 바꿔 남긴다 (사용자 폴더 이름이 남지 않게).
- 뷰 만들기는 duckdb_engine.worker와 같다 (같은 iceberg_scan 인자).

이 파일은 bench/engines/의 "파일 하나 = 엔진 하나" 규칙의 예외다 (common.py처럼). DuckDB 실행기의
측정 흐름(새 프로세스, 콜드·웜, 섞기)과 목적이 달라서 따로 둔다.

사용법:
    python bench/engines/duckdb_profile.py --layout silver_day --scale s            # 출력만
    python bench/engines/duckdb_profile.py --layout silver_hourly --scale m --write # bench/results/explain_duckdb_*.jsonl
"""

import argparse
import json
import platform
import tempfile
from datetime import UTC, datetime
from pathlib import Path

from common import LAYOUTS, REPO_ROOT, git_info, query_path, result_fingerprint
from duckdb_engine import load_tables

RESULTS_DIR = REPO_ROOT / "bench" / "results"


# ---------- 계산 (DuckDB 없이 테스트한다) ----------


def relative_paths(value, root: str):
    """프로파일 안의 로컬 경로를 저장소 기준 상대 경로로 바꾼다 (사용자 폴더 이름을 결과 파일에 남기지 않는다).

    Windows에서는 'C:/Users/.../silver_events\\data/...'처럼 /와 \\가 섞여 나온다 (2026-12-06 노트북).
    문자열 안의 \\를 /로 맞춘 뒤 저장소 경로(root, / 구분)를 지운다. dict·list는 안쪽까지 바꾼다.
    """
    if isinstance(value, str):
        return value.replace("\\", "/").replace(root.rstrip("/") + "/", "")
    if isinstance(value, dict):
        return {key: relative_paths(item, root) for key, item in value.items()}
    if isinstance(value, list):
        return [relative_paths(item, root) for item in value]
    return value


def scan_operators(node: dict) -> list[dict]:
    """프로파일 트리에서 테이블을 읽는 연산자(operator_type TABLE_SCAN)를 모두 찾는다 (자식 포함).

    DuckDB 1.5.5에서 read_parquet는 operator_name READ_PARQUET, operator_type TABLE_SCAN으로 나오고
    extra_info에 'Total Files Read', 'Filename(s)'가 있다 (2026-12-06 노트북에서 확인).
    """
    found = []
    if node.get("operator_type") == "TABLE_SCAN":
        found.append(
            {
                key: node[key]
                for key in (
                    "operator_name",
                    "operator_type",
                    "extra_info",
                    "operator_cardinality",
                    "operator_rows_scanned",
                    "operator_timing",
                )
                if key in node
            }
        )
    for child in node.get("children", []):
        found.extend(scan_operators(child))
    return found


def query_level_metrics(profile: dict) -> dict:
    """프로파일 맨 위의 값: latency, rows_returned, cumulative_rows_scanned, total_bytes_read 등.

    자식 트리와 query_name(SQL 본문, 쿼리 파일과 같음)은 뺀다.
    주의: total_bytes_read는 로컬 Parquet 117MB를 읽은 쿼리에서 36,282로 나왔다 (2026-12-06 노트북,
    DuckDB 1.5.5). 무엇을 세는지 확인 전이라 바이트 근거로 쓰지 않는다. 바이트는 inspect_files.py의 칸별 크기를 쓴다.
    """
    return {
        key: value
        for key, value in profile.items()
        if key not in ("children", "query_name")
    }


# ---------- 실행 ----------


def profile_query(tables: dict, sql_path: Path) -> dict:
    """새 연결에서 뷰를 만들고, 프로파일링을 켜고 쿼리를 한 번 실행한다."""
    import duckdb

    con = duckdb.connect()
    con.execute("install iceberg")
    con.execute("load iceberg")
    for name, table in tables.items():
        # duckdb_engine.worker와 같은 뷰 (하네스 준비 SQL)
        con.execute(
            f"create view {name} as select * from iceberg_scan("
            f"'{table['dir']}', allow_moved_paths = true, version = '{table['version']}')"
        )
    with tempfile.TemporaryDirectory() as tmp:
        output = Path(tmp) / "profile.json"
        con.execute("pragma enable_profiling = 'json'")
        con.execute(f"pragma profiling_output = '{output.as_posix()}'")
        rows = con.execute(sql_path.read_text(encoding="utf-8")).fetchall()
        con.execute("pragma disable_profiling")
        profile = json.loads(output.read_text(encoding="utf-8"))
    row_count, result_hash = result_fingerprint(rows)
    profile = relative_paths(profile, REPO_ROOT.as_posix())
    return {
        "result_rows": row_count,
        "result_hash": result_hash,
        "engine_version": duckdb.__version__,
        "query_metrics": query_level_metrics(profile),
        "scans": scan_operators(profile),
        "profile": profile,
    }


def print_profile(name: str, run: dict) -> None:
    print(f"\n{name}: rows {run['result_rows']}")
    for key, value in run["query_metrics"].items():
        print(f"  {key}: {value}")
    for scan in run["scans"]:
        print(
            f"  [{scan.get('operator_name')}] 내보낸 행 {scan.get('operator_cardinality')}, "
            f"rows_scanned {scan.get('operator_rows_scanned')} (iceberg_scan은 18배로 나옴, 근거로 안 씀)"
        )
        print(
            f"    extra_info: {json.dumps(scan.get('extra_info'), ensure_ascii=False)}"
        )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", required=True, choices=sorted(LAYOUTS))
    parser.add_argument("--scale", required=True, help="xs, s, m (대소문자 무관)")
    parser.add_argument(
        "--write",
        action="store_true",
        help="bench/results/explain_duckdb_*.jsonl에 남긴다",
    )
    args = parser.parse_args()
    scale = args.scale.lower()

    tables = load_tables(args.layout, scale)
    profiled_at = datetime.now(UTC)
    rows = []
    for name in LAYOUTS[args.layout]["queries"]:
        run = profile_query(tables, query_path(args.layout, "duckdb", name))
        print_profile(name, run)
        rows.append(
            {
                "kind": "duckdb_profile",
                "layout_id": args.layout,
                "query_set": LAYOUTS[args.layout]["query_set"],
                "scale": scale.upper(),
                "query": name,
                "iceberg_snapshot_id": {n: t["snapshot_id"] for n, t in tables.items()},
                "client": f"{platform.system()} {platform.machine()}",
                "profiled_at": profiled_at.isoformat(),
                **git_info(),
                **run,
            }
        )

    if args.write:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = profiled_at.strftime("%Y%m%dT%H%M%SZ")
        out = RESULTS_DIR / f"explain_duckdb_{args.layout}_{scale}_{stamp}.jsonl"
        with out.open("x", encoding="utf-8") as f:  # 새 파일만 만든다 (CLAUDE.md §5-2)
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(f"\n기록: {out}")


if __name__ == "__main__":
    main()
