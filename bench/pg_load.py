"""규모별 고정 테이블의 로컬 사본을 PostgreSQL에 적재한다 (CLAUDE.md §5-12, ADR-008·015·028·029).

PG 레이아웃 두 가지를 스키마 하나씩으로 따로 만든다 (스키마 이름 <레이아웃>_<규모>_<heap|index>):
- heap: 인덱스 없음
- index: 같은 적재 + silver_events에 created_at BRIN, repo_id B-tree

순서: DuckDB가 사본(bench/fetch_tables.py로 받은 것)을 CSV로 내보냄 → COPY로 적재 → VACUUM ANALYZE
→ (index만) 인덱스 생성. 단계별 시간과 테이블·인덱스 크기를 결과 파일에 남긴다.
스키마가 이미 있으면 지우고 다시 만든다.

접속 정보는 PG 표준 환경 변수(PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE)로만 받는다.
정식 기록(--official)은 측정용 EC2에서만 되고 bench/results/에 쓴다. 그 밖에는 data/bench_dev_results/.

사용법:
    python bench/pg_load.py --layout silver_day --scale s --pg-layout heap
    python bench/pg_load.py --layout silver_day --scale s --pg-layout index
"""

import argparse
import json
import platform
import re
import subprocess
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data" / "bench"
TMP_DIR = REPO_ROOT / "data" / "bench_tmp"
LAYOUT_SQL = REPO_ROOT / "bench" / "layouts" / "postgres"
CONFIG_PATH = REPO_ROOT / "bench" / "config" / "postgres.toml"
RESULTS_DIR = REPO_ROOT / "bench" / "results"
DEV_RESULTS_DIR = REPO_ROOT / "data" / "bench_dev_results"
TABLES = ["silver_events", "silver_pr_labels"]
INDEX_FILES = ["index_brin_created_at.sql", "index_btree_repo_id.sql"]
PG_LAYOUTS = ["heap", "index"]
DMI_PRODUCT_NAME = Path("/sys/devices/virtual/dmi/id/product_name")


# ---------- 계산 (DB 없이 테스트한다) ----------


def schema_name(layout: str, scale: str, pg_layout: str) -> str:
    """스키마 이름. 식별자로 그대로 쓰므로 소문자·숫자·밑줄만 허용한다."""
    if pg_layout not in PG_LAYOUTS:
        raise ValueError(f"PG 레이아웃은 heap 또는 index: {pg_layout}")
    name = f"{layout}_{scale}_{pg_layout}"
    if not re.fullmatch(r"[a-z0-9_]+", name):
        raise ValueError(f"스키마 이름에 쓸 수 없는 글자: {name}")
    return name


def index_name(sql: str) -> str:
    """create index <이름> on ... 에서 이름을 꺼낸다 (크기 조회용)."""
    match = re.search(r"create index (\w+) on", sql)
    if not match:
        raise ValueError("create index 문을 찾지 못함")
    return match.group(1)


# ---------- 적재 ----------


def export_csv(table_dir: Path, metadata_file: str, out: Path) -> float:
    """DuckDB로 Iceberg 사본을 CSV로 내보낸다 (스파이크 #10과 같은 방법). 걸린 시간(초)."""
    import duckdb

    version = metadata_file.removesuffix(".metadata.json")
    con = duckdb.connect()
    con.execute("install iceberg")
    con.execute("load iceberg")
    started = time.perf_counter()
    # COPY ... TO의 파일 경로는 매개변수로 받지 않아 문자열로 넣는다 (하네스 준비, 경로는 이 스크립트가 정함).
    con.execute(
        "copy (select * from iceberg_scan(?, allow_moved_paths = true, version = ?)) "
        "to '" + out.as_posix() + "' (header false)",
        [table_dir.as_posix(), version],
    )
    return time.perf_counter() - started


def copy_csv(cur, table: str, csv_path: Path) -> float:
    """CSV를 COPY로 적재한다. 걸린 시간(초)."""
    from psycopg import sql

    statement = sql.SQL("copy {} from stdin with (format csv)").format(
        sql.Identifier(table)
    )
    started = time.perf_counter()
    with csv_path.open("rb") as f:
        with cur.copy(statement) as copy:
            while chunk := f.read(1 << 20):
                copy.write(chunk)
    return time.perf_counter() - started


def timed(conn, statement) -> float:
    started = time.perf_counter()
    conn.execute(statement)
    return time.perf_counter() - started


def instance_type() -> str | None:
    if DMI_PRODUCT_NAME.exists():
        return DMI_PRODUCT_NAME.read_text(encoding="utf-8").strip()
    return None


def git_info() -> dict:
    def git(*args: str) -> str:
        done = subprocess.run(
            ["git", *args], cwd=REPO_ROOT, capture_output=True, text=True
        )
        return done.stdout.strip()

    return {
        "git_sha": git("rev-parse", "HEAD"),
        "git_dirty": bool(git("status", "--porcelain")),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", default="silver_day")
    parser.add_argument("--scale", required=True, help="xs, s, m (대소문자 무관)")
    parser.add_argument("--pg-layout", required=True, choices=PG_LAYOUTS)
    parser.add_argument(
        "--official", action="store_true", help="측정용 EC2에서 bench/results/에 기록"
    )
    args = parser.parse_args()
    scale = args.scale.lower()
    schema = schema_name(args.layout, scale, args.pg_layout)
    config = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    if args.official and (
        platform.system() != "Linux"
        or instance_type() != config["instance_type"]
        or git_info()["git_dirty"]
    ):
        parser.error("정식 기록은 측정용 EC2에서, 커밋하지 않은 변경 없이만 됩니다.")

    import psycopg
    from psycopg import sql

    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out_dir = RESULTS_DIR if args.official else DEV_RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"postgres_load_{schema}_{run_id}.jsonl"
    TMP_DIR.mkdir(parents=True, exist_ok=True)

    with psycopg.connect(autocommit=True) as conn:
        version = conn.execute("show server_version").fetchone()[0]
        settings = {
            name: conn.execute("select current_setting(%s)", [name]).fetchone()[0]
            for name in config["settings"]
        }
        conn.execute(
            sql.SQL("drop schema if exists {} cascade").format(sql.Identifier(schema))
        )
        conn.execute(sql.SQL("create schema {}").format(sql.Identifier(schema)))
        conn.execute(sql.SQL("set search_path to {}").format(sql.Identifier(schema)))
        conn.execute((LAYOUT_SQL / "tables.sql").read_text(encoding="utf-8"))

        base = {
            "run_id": run_id,
            "engine": "postgres",
            "engine_version": version,
            "official": args.official,
            "hardware": f"EC2 {config['instance_type']}, {config['disk']}"
            if args.official
            else f"dev: {platform.system()} {platform.machine()}",
            "pg_settings": settings,
            "schema": schema,
            "layout_id": args.layout,
            "pg_layout": args.pg_layout,
            "scale": scale.upper(),
            **git_info(),
        }
        for table in TABLES:
            table_dir = DATA_DIR / f"{args.layout}_{scale}" / table
            fetched = json.loads(
                (table_dir / "_fetched.json").read_text(encoding="utf-8")
            )
            metadata = json.loads(
                (table_dir / "metadata" / fetched["metadata_file"]).read_text(
                    encoding="utf-8"
                )
            )
            csv_path = TMP_DIR / f"{schema}_{table}.csv"
            export_seconds = export_csv(table_dir, fetched["metadata_file"], csv_path)
            with conn.cursor() as cur:
                copy_seconds = copy_csv(cur, table, csv_path)
            csv_bytes = csv_path.stat().st_size
            csv_path.unlink()
            conn.execute(
                "insert into load_info values (%s, %s, now())",
                [table, metadata["current-snapshot-id"]],
            )
            vacuum_seconds = timed(
                conn, sql.SQL("vacuum analyze {}").format(sql.Identifier(table))
            )
            rows = conn.execute(
                sql.SQL("select count(*) from {}").format(sql.Identifier(table))
            ).fetchone()[0]
            heap_bytes = conn.execute("select pg_table_size(%s)", [table]).fetchone()[0]
            record = {
                **base,
                "step": "load",
                "table": table,
                "iceberg_snapshot_id": metadata["current-snapshot-id"],
                "rows": rows,
                "csv_bytes": csv_bytes,
                "export_csv_seconds": round(export_seconds, 3),
                "copy_seconds": round(copy_seconds, 3),
                "vacuum_analyze_seconds": round(vacuum_seconds, 3),
                "table_bytes": heap_bytes,
                "measured_at": datetime.now(UTC).isoformat(),
            }
            _append(out, record)
            print(
                f"{schema}.{table}: {rows}행, COPY {copy_seconds:.1f}초, {heap_bytes / 1e6:.1f}MB"
            )

        if args.pg_layout == "index":
            for file_name in INDEX_FILES:
                index_sql = (LAYOUT_SQL / file_name).read_text(encoding="utf-8")
                seconds = timed(conn, index_sql)
                name = index_name(index_sql)
                size = conn.execute("select pg_relation_size(%s)", [name]).fetchone()[0]
                _append(
                    out,
                    {
                        **base,
                        "step": "index",
                        "table": "silver_events",
                        "index": name,
                        "create_seconds": round(seconds, 3),
                        "index_bytes": size,
                        "measured_at": datetime.now(UTC).isoformat(),
                    },
                )
                print(f"{schema}.{name}: {seconds:.1f}초, {size / 1e6:.1f}MB")
            conn.execute("analyze silver_events")
    print(f"\n기록: {out}")


def _append(path: Path, row: dict) -> None:
    # 추가만 한다 (CLAUDE.md §5-2).
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


if __name__ == "__main__":
    main()
