"""DuckDB 벤치마크 실행기 (4단계, CLAUDE.md §5, ADR-010·017·028·029).

규모별 고정 테이블의 로컬 사본(bench/fetch_tables.py로 받은 것)을 읽는다.
레이아웃마다 담은 테이블과 재는 쿼리는 common.LAYOUTS에 있다 (5단계 변형 테이블, ADR-031).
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
    python bench/engines/duckdb_engine.py --layout bronze_day --scale s            # E5 (bronze Q4)
    python bench/engines/duckdb_engine.py --layout silver_day --scale m --data-location s3 --allow-cloud --official  # 로컬 vs S3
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
    LAYOUTS,
    REPO_ROOT,
    append_result,
    git_info,
    instance_type,
    official_problems,
    print_summary,
    query_path,
    result_fingerprint,
    round_orders,
)

CONFIG_PATH = REPO_ROOT / "bench" / "config" / "duckdb.toml"
DATA_DIR = REPO_ROOT / "data" / "bench"
RESULTS_DIR = REPO_ROOT / "bench" / "results"
DEV_RESULTS_DIR = REPO_ROOT / "data" / "bench_dev_results"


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


def view_sql(name: str, table: dict) -> str:
    """뷰 하나를 만드는 하네스 준비 SQL (벤치마크 SQL은 .sql 파일).

    뷰 정의에는 매개변수를 쓸 수 없어 경로를 넣는다. 경로는 _fetched.json에서 온 값이다.
    - 로컬 사본: 메타데이터 안 경로가 s3://로 남아 있어 allow_moved_paths가 필요하다 (스파이크 #8)
    - S3 직접 읽기(ADR-011 "로컬 vs S3" 비교): 원본 테이블 위치를 그대로 읽는다
    """
    if "s3_location" in table:
        return (
            f"create view {name} as select * from iceberg_scan("
            f"'{table['s3_location']}', version = '{table['version']}')"
        )
    return (
        f"create view {name} as select * from iceberg_scan("
        f"'{table['dir']}', allow_moved_paths = true, version = '{table['version']}')"
    )


# ---------- 측정 한 번 (새 프로세스에서 실행) ----------


def worker(sql_path: Path, tables: dict) -> dict:
    """뷰를 만들고 쿼리 하나를 실행해 시간과 결과 해시를 돌려준다."""
    import duckdb

    con = duckdb.connect()
    con.execute("install iceberg")
    con.execute("load iceberg")
    s3_regions = {t["s3_region"] for t in tables.values() if "s3_location" in t}
    if s3_regions:
        # S3 직접 읽기: 접속 정보는 AWS 기본 순서(환경 변수 → 프로필 → EC2 인스턴스 역할)로 찾는다
        for extension in ("httpfs", "aws"):
            con.execute(f"install {extension}")
            con.execute(f"load {extension}")
        con.execute(
            "create secret bench_s3 (type s3, provider credential_chain, "
            f"region '{s3_regions.pop()}')"
        )
    for name, table in tables.items():
        con.execute(view_sql(name, table))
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


def load_tables(layout: str, scale: str, s3_region: str | None = None) -> dict:
    """로컬 사본의 폴더, Iceberg 버전, 스냅샷 ID (fetch_tables.py가 남긴 _fetched.json).

    s3_region을 주면 S3 직접 읽기: 원본 위치(_fetched.json의 source_location)를 함께 넣는다.
    로컬 사본의 메타데이터로 스냅샷 ID를 확인하므로 S3에서도 같은 스냅샷을 읽는다 (같은 version 파일).
    """
    tables = {}
    for name in LAYOUTS[layout]["tables"]:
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
        if s3_region:
            # Glue 위치는 '/'로 끝난다. 그대로 두면 DuckDB가 '.../silver_events//metadata/...'를 찾아 실패한다
            # (S3에서 '//'는 다른 키, 2026-12-06 노트북에서 확인)
            tables[name]["s3_location"] = fetched["source_location"].rstrip("/")
            tables[name]["s3_region"] = s3_region
    return tables


def base_metadata(config, layout, scale, tables, official, run_id, seed) -> dict:
    """결과 행마다 붙는 공통 칸 (CLAUDE.md §5-3). 버킷 이름(계정 ID)은 남기지 않는다."""
    first_table = next(iter(tables.values()))
    reads_s3 = "s3_location" in first_table
    if reads_s3:
        location = (
            f"s3 {first_table['s3_region']} direct read of {first_table['database']}"
        )
    else:
        location = f"local copy of {first_table['database']}"
        location += " (same-region S3 → EC2, transfer cost 0)" if official else " (dev)"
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
        "data_location": location,
        # 리포트·판정이 로컬 측정과 섞지 않게 구분한다 (ADR-011 "로컬 vs S3"는 따로 보고)
        "data_location_id": "s3" if reads_s3 else "local",
        "iceberg_snapshot_id": {n: t["snapshot_id"] for n, t in tables.items()},
        "layout_id": layout,
        "query_set": LAYOUTS[layout]["query_set"],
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
    run = run_in_new_process(query_path(meta["layout_id"], "duckdb", name), tables)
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
    queries = LAYOUTS[meta["layout_id"]]["queries"]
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
        round_orders(queries, config["cold_repeats"], rng), 1
    ):
        for name in order:
            record(measure_one(meta, config, tables, name, "cold", repeat))

    for _ in range(config["warm_warmup"]):
        for name in queries:
            run_in_new_process(query_path(meta["layout_id"], "duckdb", name), tables)
    for repeat, order in enumerate(
        round_orders(queries, config["warm_repeats"], rng), 1
    ):
        for name in order:
            record(measure_one(meta, config, tables, name, "warm", repeat))
    return rows


def main() -> None:
    if len(sys.argv) == 4 and sys.argv[1] == "--worker":
        print(json.dumps(worker(Path(sys.argv[2]), json.loads(sys.argv[3]))))
        return

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", default="silver_day", choices=sorted(LAYOUTS))
    parser.add_argument("--scale", required=True, help="xs, s, m (대소문자 무관)")
    parser.add_argument(
        "--official",
        action="store_true",
        help="정식 측정. 측정용 EC2에서만 되고 결과를 bench/results/에 쓴다",
    )
    parser.add_argument(
        "--data-location",
        choices=["local", "s3"],
        default="local",
        help="s3 = 로컬 사본 대신 S3에서 바로 읽기 (ADR-011 1회 비교). S3 요청·전송 비용이 들어 --allow-cloud 필요",
    )
    parser.add_argument(
        "--allow-cloud",
        action="store_true",
        help="S3 직접 읽기의 비용을 허용한다 (CLAUDE.md §6)",
    )
    args = parser.parse_args()
    if args.data_location == "s3" and not args.allow_cloud:
        parser.error("S3에서 읽으면 요청·전송 비용이 듭니다. --allow-cloud를 붙이세요.")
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

    s3_region = config["s3_region"] if args.data_location == "s3" else None
    tables = load_tables(args.layout, scale, s3_region)
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    seed = random.SystemRandom().randrange(2**31)
    out_dir = RESULTS_DIR if args.official else DEV_RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    prefix = "duckdb_s3" if args.data_location == "s3" else "duckdb"
    out = out_dir / f"{prefix}_{args.layout}_{scale}_{run_id}.jsonl"

    meta = base_metadata(
        config, args.layout, scale, tables, args.official, run_id, seed
    )
    rows = measure(config, tables, meta, out, seed)
    print_summary(rows, LAYOUTS[args.layout]["queries"])
    print(f"\n결과: {out}")


if __name__ == "__main__":
    main()
