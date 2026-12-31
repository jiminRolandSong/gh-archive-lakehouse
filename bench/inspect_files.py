"""벤치마크 테이블 로컬 사본의 파일·행 그룹 구조를 기록한다 (5단계, ADR-031 결정 3).

E1(파티션)·E2(작은 파일)의 원인을 설명하려면 "어떤 파일이 몇 개, 행 그룹이 몇 개, 행 그룹마다
created_at·repo_id 범위가 어떤가"와 "칸마다 몇 바이트인가"가 필요하다. 이 스크립트는 그것을 Parquet 메타데이터에서 읽는다.
- 쿼리를 실행하지 않는다. 측정 시간과 상관없는 저장 구조 사실이라 어디서 만들어도 값이 같다
  (그래서 노트북에서 만든 기록도 --write로 bench/results/에 남길 수 있다. 시간 칸이 없다).
- DuckDB 기본 기능(parquet_metadata, parquet_file_metadata)만 쓴다. iceberg 확장이 필요 없다.
- 데이터 파일 목록 = 로컬 사본 data/ 아래의 Parquet 전부. 고정 테이블은 만든 뒤 바꾸지 않아서(ADR-029)
  모두 현재 스냅샷의 파일이다. 그래도 현재 스냅샷 요약(total-data-files, total-records, total-files-size)과
  맞는지 확인하고, 다르면 멈춘다 (지난 스냅샷 파일이 섞였다는 뜻).
- 쿼리가 실제로 읽은 파일·바이트(프로파일)는 따로 기록한다 (engines/duckdb_profile.py).

사용법:
    python bench/inspect_files.py --layout silver_day --scale s            # 출력만
    python bench/inspect_files.py --layout silver_day --scale s --write    # bench/results/files_*.jsonl
"""

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

from engines.common import LAYOUTS, git_info

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data" / "bench"
RESULTS_DIR = REPO_ROOT / "bench" / "results"
SQL_DIR = REPO_ROOT / "bench" / "inspect"


# ---------- 계산 (DuckDB·파일 없이 테스트한다) ----------


def current_snapshot_summary(metadata: dict) -> dict:
    """Iceberg 메타데이터에서 현재 스냅샷의 id와 요약(total-*)을 꺼낸다."""
    snapshot_id = metadata["current-snapshot-id"]
    for snapshot in metadata["snapshots"]:
        if snapshot["snapshot-id"] == snapshot_id:
            return {"snapshot_id": snapshot_id, **snapshot["summary"]}
    raise ValueError(f"현재 스냅샷 {snapshot_id}가 snapshots 목록에 없다")


def snapshot_problems(summary: dict, files: list[dict]) -> list[str]:
    """로컬 파일 목록이 현재 스냅샷 요약과 맞는지. 맞으면 빈 목록."""
    checks = [
        ("total-data-files", len(files)),
        ("total-records", sum(f["record_count"] for f in files)),
        ("total-files-size", sum(f["file_bytes"] for f in files)),
    ]
    return [
        f"{key}: 스냅샷 {summary[key]} vs 로컬 {local}"
        for key, local in checks
        if int(summary[key]) != local
    ]


def partition_of(relative_path: str) -> str:
    """data/ 아래 경로에서 파티션 폴더(예: created_at_day=2026-07-22). 파티션이 없으면 빈 문자열."""
    parts = relative_path.split("/")
    return "/".join(p for p in parts[:-1] if "=" in p)


def total_column_sizes(per_file: list[list[dict]]) -> list[dict]:
    """파일별 칸 크기를 테이블 전체로 더한다. 압축 바이트가 큰 칸부터."""
    totals = {}
    for columns in per_file:
        for column in columns:
            total = totals.setdefault(
                column["column_name"],
                {"compressed_bytes": 0, "uncompressed_bytes": 0, "encodings": set()},
            )
            total["compressed_bytes"] += column["compressed_bytes"]
            total["uncompressed_bytes"] += column["uncompressed_bytes"]
            # 파일마다 순서만 다른 목록('RLE, PLAIN' / 'PLAIN, RLE')이 따로 세지 않게 낱개로 나눠 모은다
            for encoding in column["encodings"].replace("/", ",").split(","):
                total["encodings"].add(encoding.strip())
    rows = [
        {
            "column_name": name,
            "compressed_bytes": total["compressed_bytes"],
            "uncompressed_bytes": total["uncompressed_bytes"],
            "encodings": ", ".join(sorted(total["encodings"])),
        }
        for name, total in totals.items()
    ]
    return sorted(rows, key=lambda r: r["compressed_bytes"], reverse=True)


# ---------- 파일 ----------


def as_dicts(cursor) -> list[dict]:
    names = [d[0] for d in cursor.description]
    return [dict(zip(names, row, strict=True)) for row in cursor.fetchall()]


def inspect_table(con, table_dir: Path) -> dict:
    """테이블 하나: 현재 스냅샷, 파일별 행 그룹, 칸 크기 합계."""
    fetched = json.loads((table_dir / "_fetched.json").read_text(encoding="utf-8"))
    metadata_path = table_dir / "metadata" / fetched["metadata_file"]
    summary = current_snapshot_summary(
        json.loads(metadata_path.read_text(encoding="utf-8"))
    )
    sql = {
        name: (SQL_DIR / f"{name}.sql").read_text(encoding="utf-8")
        for name in ("file_info", "row_groups", "column_sizes")
    }

    files, column_sizes = [], []
    data_dir = table_dir / "data"
    for path in sorted(data_dir.rglob("*.parquet")):
        relative = path.relative_to(data_dir).as_posix()
        info = as_dicts(con.execute(sql["file_info"], [path.as_posix()]))[0]
        row_groups = as_dicts(con.execute(sql["row_groups"], [path.as_posix()]))
        files.append(
            {
                "file": relative,
                "partition": partition_of(relative),
                "file_bytes": path.stat().st_size,
                "record_count": info["num_rows"],
                "row_group_count": info["num_row_groups"],
                "created_by": info["created_by"],
                "row_groups": sorted(row_groups, key=lambda r: r["row_group_id"]),
            }
        )
        column_sizes.append(
            as_dicts(con.execute(sql["column_sizes"], [path.as_posix()]))
        )

    problems = snapshot_problems(summary, files)
    if problems:
        raise SystemExit(
            f"{table_dir}: 로컬 파일이 현재 스냅샷과 다르다 ({'; '.join(problems)}). "
            "fetch_tables.py로 다시 받는다."
        )
    return {
        "database": fetched["database"],
        "snapshot_id": summary["snapshot_id"],
        "files": files,
        "columns": total_column_sizes(column_sizes),
    }


def print_table(name: str, table: dict) -> None:
    files = table["files"]
    print(
        f"\n{name}: 파일 {len(files)}개, "
        f"행 그룹 {sum(f['row_group_count'] for f in files)}개, "
        f"{sum(f['file_bytes'] for f in files):,} 바이트 (스냅샷 {table['snapshot_id']})"
    )
    for f in files:
        for rg in f["row_groups"]:
            print(
                f"  {f['partition'] or '(파티션 없음)':28} rg{rg['row_group_id']:<3} "
                f"{rg['row_count']:>10,}행 {rg['compressed_bytes']:>13,}B  "
                f"created_at {rg['created_at_min']} ~ {rg['created_at_max']}  "
                f"repo_id {rg['repo_id_min']} ~ {rg['repo_id_max']}"
            )
    print("  칸별 압축 바이트:")
    for c in table["columns"]:
        print(f"    {c['column_name']:14} {c['compressed_bytes']:>13,}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", required=True, choices=sorted(LAYOUTS))
    parser.add_argument("--scale", required=True, help="xs, s, m (대소문자 무관)")
    parser.add_argument(
        "--write", action="store_true", help="bench/results/files_*.jsonl에 남긴다"
    )
    args = parser.parse_args()
    scale = args.scale.lower()

    import duckdb

    con = duckdb.connect()
    inspected_at = datetime.now(UTC)
    rows = []
    for name in LAYOUTS[args.layout]["tables"]:
        table_dir = DATA_DIR / f"{args.layout}_{scale}" / name
        if not (table_dir / "_fetched.json").exists():
            raise SystemExit(
                f"{table_dir}가 없다. 먼저: python bench/fetch_tables.py "
                f"--layout {args.layout} --scale {scale}"
            )
        table = inspect_table(con, table_dir)
        print_table(name, table)
        rows.append(
            {
                "kind": "file_structure",
                "layout_id": args.layout,
                "scale": scale.upper(),
                "table": name,
                "duckdb_version": duckdb.__version__,
                "inspected_at": inspected_at.isoformat(),
                **git_info(),
                **table,
            }
        )

    if args.write:
        RESULTS_DIR.mkdir(parents=True, exist_ok=True)
        stamp = inspected_at.strftime("%Y%m%dT%H%M%SZ")
        out = RESULTS_DIR / f"files_{args.layout}_{scale}_{stamp}.jsonl"
        with out.open("x", encoding="utf-8") as f:  # 새 파일만 만든다 (CLAUDE.md §5-2)
            for row in rows:
                f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
        print(f"\n기록: {out}")


if __name__ == "__main__":
    main()
