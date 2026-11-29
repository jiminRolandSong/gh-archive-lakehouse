"""DuckDB 벤치마크 실행기 (4단계, CLAUDE.md §5, ADR-010·017·028·029).

규모별 고정 테이블의 로컬 사본(bench/fetch_tables.py로 받은 것)을 읽는다.
- 측정 한 번 = 새 프로세스 하나 (bench/CACHES.md). DuckDB 자체 버퍼가 남지 않는다.
- 콜드: OS 페이지 캐시를 비운 뒤 실행 (Linux, sudo 필요). 웜: 캐시를 두고 실행, 쿼리마다 웜업 1회를 버린다.
- 쿼리 순서는 라운드마다 섞는다. 결과 캐시 기능은 DuckDB에 없다.
- 시간은 쿼리 실행과 결과 받기만 잰다 (프로세스 시작, 확장 불러오기, 뷰 만들기는 뺀다).
- 결과 해시(common.result_fingerprint)로 엔진 간 정합성을 확인한다.

정식 측정(--official)은 측정용 EC2(m7i.xlarge, ADR-017)에서만 되고, 결과는 bench/results/에 쓴다.
그 밖의 곳(노트북 등)에서는 결과를 data/bench_dev_results/에 쓴다 (git에 남기지 않는다, CLAUDE.md §5-14).

사용법:
    python bench/engines/duckdb_engine.py --layout silver_day --scale s            # 개발
    python bench/engines/duckdb_engine.py --layout silver_day --scale m --official # EC2
    make bench ENGINE=duckdb LAYOUT=silver_day SCALE=m ARGS=--official
"""

import argparse
import json
import platform
import random
import subprocess
import sys
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from common import (
    REPO_ROOT,
    append_result,
    git_info,
    result_fingerprint,
    round_orders,
    summarize,
)

QUERY_DIR = REPO_ROOT / "bench" / "queries" / "v1" / "duckdb"
CONFIG_PATH = REPO_ROOT / "bench" / "config" / "duckdb.toml"
DATA_DIR = REPO_ROOT / "data" / "bench"
RESULTS_DIR = REPO_ROOT / "bench" / "results"
DEV_RESULTS_DIR = REPO_ROOT / "data" / "bench_dev_results"
QUERIES = [
    "q1_trending_repos",
    "q2_contributor_retention",
    "q3_language_trends",
    "q4_label_usage",
    "q5_one_day",
    "q6_one_repo",
    "q7a_all_columns",
    "q7b_two_columns",
]
TABLES = ["silver_events", "silver_pr_labels"]
# EC2(Nitro)는 이 파일에 인스턴스 종류를 적어 둔다 (예: m7i.xlarge).
DMI_PRODUCT_NAME = Path("/sys/devices/virtual/dmi/id/product_name")


# ---------- 계산 (DuckDB·디스크 없이 테스트한다) ----------


def iceberg_version(metadata_file: str) -> str:
    """00001-abc.metadata.json → 00001-abc (iceberg_scan의 version 인자, 스파이크 #8 C1)."""
    suffix = ".metadata.json"
    if not metadata_file.endswith(suffix):
        raise ValueError(f"메타데이터 파일 이름이 아님: {metadata_file}")
    return metadata_file[: -len(suffix)]


def current_snapshot_id(metadata: dict) -> int:
    """Iceberg 메타데이터 JSON의 현재 스냅샷 ID."""
    return metadata["current-snapshot-id"]


def query_cost_usd(seconds: float, hourly_usd: float) -> float:
    """EC2 시간당 요금 × 실행 시간 (CLAUDE.md §5-11)."""
    return seconds * hourly_usd / 3600


def official_problems(
    system: str, instance_type: str | None, expected: str, git_dirty: bool
) -> list[str]:
    """정식 측정을 막는 이유 목록. 비어 있으면 정식 측정 가능."""
    problems = []
    if system != "Linux":
        problems.append(f"Linux가 아님 ({system})")
    if instance_type != expected:
        problems.append(f"인스턴스가 {expected}가 아님 ({instance_type})")
    if git_dirty:
        problems.append("커밋하지 않은 변경이 있음 (결과의 git SHA와 코드가 달라진다)")
    return problems


# ---------- 측정 한 번 (새 프로세스에서 실행) ----------


def worker(sql_path: Path, tables: dict) -> dict:
    """뷰를 만들고 쿼리 하나를 실행해 시간과 결과 해시를 돌려준다."""
    import duckdb

    con = duckdb.connect()
    con.execute("install iceberg")
    con.execute("load iceberg")
    for name, table in tables.items():
        # 하네스 준비 SQL이다 (벤치마크 SQL은 .sql 파일). 뷰 정의에는 매개변수를 쓸 수 없어 경로를 넣는다.
        con.execute(
            f"create view {name} as select * from iceberg_scan("
            f"'{table['dir']}', allow_moved_paths = true, version = '{table['version']}')"
        )
    sql = sql_path.read_text(encoding="utf-8")

    started = time.perf_counter()
    rows = con.execute(sql).fetchall()
    client_seconds = time.perf_counter() - started

    row_count, result_hash = result_fingerprint(rows)
    settings = dict(
        con.execute(
            "select name, value from duckdb_settings() "
            "where name in ('memory_limit', 'threads')"
        ).fetchall()
    )
    return {
        "client_seconds": round(client_seconds, 3),
        "result_rows": row_count,
        "result_hash": result_hash,
        "engine_version": duckdb.__version__,
        "duckdb_memory_limit": settings["memory_limit"],
        "duckdb_threads": int(settings["threads"]),
    }


def run_in_new_process(sql_path: Path, tables: dict) -> dict:
    command = [
        sys.executable,
        __file__,
        "--worker",
        str(sql_path),
        json.dumps(tables),
    ]
    done = subprocess.run(command, capture_output=True, text=True, check=False)
    if done.returncode != 0:
        raise RuntimeError(f"{sql_path.name} 실행 실패:\n{done.stderr}")
    return json.loads(done.stdout)


def drop_os_cache() -> bool:
    """OS 페이지 캐시를 비운다 (bench/CACHES.md). Linux에서 sudo가 될 때만 성공한다."""
    if platform.system() != "Linux":
        return False
    done = subprocess.run(
        ["sudo", "-n", "sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches"],
        capture_output=True,
        check=False,
    )
    return done.returncode == 0


# ---------- 준비 ----------


def load_tables(layout: str, scale: str) -> dict:
    """로컬 사본의 폴더, Iceberg 버전, 스냅샷 ID (fetch_tables.py가 남긴 _fetched.json)."""
    tables = {}
    for name in TABLES:
        table_dir = DATA_DIR / f"{layout}_{scale}" / name
        fetched_path = table_dir / "_fetched.json"
        if not fetched_path.exists():
            raise SystemExit(
                f"{table_dir}가 없습니다. 먼저 실행하세요: "
                f"python bench/fetch_tables.py --layout {layout} --scale {scale}"
            )
        fetched = json.loads(fetched_path.read_text(encoding="utf-8"))
        metadata_path = table_dir / "metadata" / fetched["metadata_file"]
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        tables[name] = {
            "dir": table_dir.as_posix(),
            "version": iceberg_version(fetched["metadata_file"]),
            "snapshot_id": current_snapshot_id(metadata),
            "database": fetched["database"],
        }
    return tables


def instance_type() -> str | None:
    if DMI_PRODUCT_NAME.exists():
        return DMI_PRODUCT_NAME.read_text(encoding="utf-8").strip()
    return None


def base_metadata(config, layout, scale, tables, official, run_id, seed) -> dict:
    """결과 행마다 붙는 공통 칸 (CLAUDE.md §5-3). 버킷 이름(계정 ID)은 남기지 않는다."""
    if official:
        hardware = f"EC2 {config['instance_type']}, {config['disk']}"
    else:
        hardware = f"dev: {platform.system()} {platform.machine()}"
    return {
        "run_id": run_id,
        "engine": "duckdb",
        "official": official,
        "hardware": hardware,
        "client": f"{platform.system()} {platform.release()}, Python {platform.python_version()}",
        "data_location": f"local copy of {tables['silver_events']['database']}"
        + (" (same-region S3 → EC2, transfer cost 0)" if official else " (dev)"),
        "iceberg_snapshot_id": {n: t["snapshot_id"] for n, t in tables.items()},
        "layout_id": layout,
        "scale": scale.upper(),
        "shuffle_seed": seed,
        "ec2_hourly_usd": config["ec2_hourly_usd"],
        "ec2_price_checked": config["ec2_price_checked"],
        **git_info(),
    }


# ---------- 측정 ----------


def measure_one(meta, config, tables, name, mode, repeat) -> dict:
    cache_dropped = drop_os_cache() if mode == "cold" else None
    if meta["official"] and mode == "cold" and not cache_dropped:
        raise RuntimeError("OS 캐시 비우기 실패: 콜드 측정이 성립하지 않아 멈춥니다.")
    run = run_in_new_process(QUERY_DIR / f"{name}.sql", tables)
    return {
        **meta,
        "query": name,
        "mode": mode,
        "repeat": repeat,
        "os_cache_dropped": cache_dropped,
        **run,
        "cost_usd": round(
            query_cost_usd(run["client_seconds"], config["ec2_hourly_usd"]), 8
        ),
        "measured_at": datetime.now(UTC).isoformat(),
    }


def measure(config, tables, meta, out: Path, seed: int) -> list[dict]:
    rng = random.Random(seed)
    rows = []

    def record(row: dict) -> None:
        append_result(out, row)
        rows.append(row)
        print(
            f"{row['mode']:4} #{row['repeat']} {row['query']:26} "
            f"{row['client_seconds']:8.3f}s  rows {row['result_rows']}"
        )

    for repeat, order in enumerate(
        round_orders(QUERIES, config["cold_repeats"], rng), 1
    ):
        for name in order:
            record(measure_one(meta, config, tables, name, "cold", repeat))

    for _ in range(config["warm_warmup"]):
        for name in QUERIES:
            run_in_new_process(QUERY_DIR / f"{name}.sql", tables)
    for repeat, order in enumerate(
        round_orders(QUERIES, config["warm_repeats"], rng), 1
    ):
        for name in order:
            record(measure_one(meta, config, tables, name, "warm", repeat))
    return rows


def print_summary(rows: list[dict]) -> None:
    print("\n쿼리 / 모드: 중앙값(최소~최대), 결과 해시 개수")
    for name in QUERIES:
        for mode in ["cold", "warm"]:
            picked = [r for r in rows if r["query"] == name and r["mode"] == mode]
            s = summarize([r["client_seconds"] for r in picked])
            hashes = {r["result_hash"] for r in picked}
            print(
                f"{name:26} {mode:4} {s['median']:.3f}s "
                f"({s['min']:.3f}~{s['max']:.3f}), 해시 {len(hashes)}개"
            )


def main() -> None:
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        print(json.dumps(worker(Path(sys.argv[2]), json.loads(sys.argv[3]))))
        return

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", default="silver_day")
    parser.add_argument("--scale", required=True, help="xs, s, m (대소문자 무관)")
    parser.add_argument(
        "--official",
        action="store_true",
        help="정식 측정. 측정용 EC2에서만 되고 결과를 bench/results/에 쓴다",
    )
    args = parser.parse_args()
    scale = args.scale.lower()

    config = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if args.official:
        problems = official_problems(
            platform.system(),
            instance_type(),
            config["instance_type"],
            git_info()["git_dirty"],
        )
        if problems:
            parser.error("정식 측정을 할 수 없습니다: " + "; ".join(problems))
        if not drop_os_cache():
            parser.error(
                "OS 캐시를 비울 수 없습니다 (sudo -n 확인). 콜드 측정이 성립하지 않습니다."
            )

    tables = load_tables(args.layout, scale)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    seed = random.SystemRandom().randrange(2**31)
    out_dir = RESULTS_DIR if args.official else DEV_RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"duckdb_{args.layout}_{scale}_{run_id}.jsonl"

    meta = base_metadata(
        config, args.layout, scale, tables, args.official, run_id, seed
    )
    rows = measure(config, tables, meta, out, seed)
    print_summary(rows)
    print(f"\n결과: {out}")


if __name__ == "__main__":
    main()
