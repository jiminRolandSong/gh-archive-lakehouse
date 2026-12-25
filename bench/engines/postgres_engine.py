"""PostgreSQL 벤치마크 실행기 (4단계, CLAUDE.md §5-12, ADR-008·010·015·028·029).

bench/pg_load.py로 적재한 스키마(<레이아웃>_<규모>_<heap|index>)를 search_path로 골라 읽는다.
- 측정 한 번 = 새 접속 하나. 서버는 계속 켜져 있으므로 공유 버퍼는 측정 사이에 남는다.
- 콜드: PostgreSQL 서비스 재시작(공유 버퍼 비우기) + OS 페이지 캐시 비우기 (bench/CACHES.md, Linux만).
  웜: 그대로 실행, 쿼리마다 웜업 1회를 버린다. 쿼리 순서는 라운드마다 섞는다. 결과 캐시 기능은 없다.
- 시간은 쿼리 실행과 결과 받기만 잰다 (접속, search_path 설정은 뺀다).
- 실행 제한(query_limit_seconds, ADR-033 결정 8)을 넘은 쿼리는 멈춘다. 그 쿼리·모드의 남은 반복은 하지 않고
  timed_out 행 하나만 남긴다. 이 행에는 시간·해시 칸이 없어 중앙값과 정합성 계산에 들어가지 않는다.
- 서버 설정(ADR-028)은 서버가 보고하는 값을 결과 행마다 기록한다. 정식 측정은 설정 파일 값과 같을 때만 된다.
- 접속 정보는 PG 표준 환경 변수(PGHOST, PGPORT, PGUSER, PGPASSWORD, PGDATABASE)로만 받는다.

정식 측정(--official)은 측정용 EC2(m7i.xlarge, ADR-017)에서만 되고 결과는 bench/results/에 쓴다.

사용법:
    python bench/engines/postgres_engine.py --layout silver_day --scale s --pg-layout heap
    make bench ENGINE=postgres LAYOUT=silver_day SCALE=m ARGS="--pg-layout index --official"
"""

import argparse
import platform
import random
import subprocess
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from common import (
    QUERIES,
    REPO_ROOT,
    append_result,
    git_info,
    instance_type,
    official_problems,
    print_summary,
    result_fingerprint,
    round_orders,
)

QUERY_DIR = REPO_ROOT / "bench" / "queries" / "v1" / "postgres"
CONFIG_PATH = REPO_ROOT / "bench" / "config" / "postgres.toml"
RESULTS_DIR = REPO_ROOT / "bench" / "results"
DEV_RESULTS_DIR = REPO_ROOT / "data" / "bench_dev_results"
PG_LAYOUTS = ["heap", "index"]


# ---------- 계산 (DB 없이 테스트한다) ----------


def query_cost_usd(seconds: float, hourly_usd: float) -> float:
    """EC2 시간당 요금 × 실행 시간 (CLAUDE.md §5-11)."""
    return seconds * hourly_usd / 3600


def settings_problems(actual: dict, expected: dict) -> list[str]:
    """서버 설정이 ADR-028 값과 다른 항목."""
    return [
        f"{name} = {actual.get(name)} (기대 {value})"
        for name, value in expected.items()
        if actual.get(name) != value
    ]


# ---------- PostgreSQL ----------


def connect(schema: str):
    import psycopg
    from psycopg import sql

    conn = psycopg.connect(autocommit=True)
    conn.execute(sql.SQL("set search_path to {}").format(sql.Identifier(schema)))
    return conn


def run_query(schema: str, sql_text: str, limit_seconds: int) -> dict | None:
    """새 접속에서 쿼리 하나를 실행하고 시간과 결과 해시를 돌려준다. 실행 제한을 넘으면 None."""
    from psycopg.errors import QueryCanceled

    with connect(schema) as conn:
        conn.execute(
            "select set_config('statement_timeout', %s, false)", [f"{limit_seconds}s"]
        )
        started = time.perf_counter()
        try:
            rows = conn.execute(sql_text).fetchall()
        except QueryCanceled:
            return None
        client_seconds = time.perf_counter() - started
    row_count, result_hash = result_fingerprint(rows)
    return {
        "client_seconds": round(client_seconds, 3),
        "result_rows": row_count,
        "result_hash": result_hash,
    }


def server_info(schema: str, setting_names) -> tuple[str, dict, dict]:
    """서버 버전, 서버가 보고하는 설정, 적재한 Iceberg 스냅샷 ID (pg_load.py의 load_info)."""
    with connect(schema) as conn:
        version = conn.execute("show server_version").fetchone()[0]
        settings = {
            name: conn.execute("select current_setting(%s)", [name]).fetchone()[0]
            for name in setting_names
        }
        snapshots = dict(
            conn.execute(
                "select table_name, iceberg_snapshot_id from load_info"
            ).fetchall()
        )
    return version, settings, snapshots


def schema_exists(schema: str) -> bool:
    with connect(schema) as conn:
        found = conn.execute(
            "select count(*) from information_schema.tables where table_schema = %s",
            [schema],
        ).fetchone()[0]
    return found > 0


def make_cold(service: str, schema: str) -> bool:
    """서비스 재시작 + OS 캐시 비우기 (bench/CACHES.md). Linux에서 sudo가 될 때만 성공한다."""
    if platform.system() != "Linux":
        return False
    steps = [
        ["sudo", "-n", "systemctl", "restart", service],
        ["sudo", "-n", "sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches"],
    ]
    for step in steps:
        if subprocess.run(step, capture_output=True, check=False).returncode != 0:
            return False
    for _ in range(60):  # 재시작 뒤 접속이 될 때까지 기다린다
        try:
            connect(schema).close()
            return True
        except Exception:
            time.sleep(1)
    return False


# ---------- 측정 ----------


def measure(config, schema, sqls, meta, out: Path, seed: int) -> list[dict]:
    rng = random.Random(seed)
    limit = config["query_limit_seconds"]
    rows = []
    over_limit = set()  # 실행 제한을 넘은 (쿼리, 모드)

    def record_over_limit(name: str, mode: str, repeat: int) -> None:
        over_limit.add((name, mode))
        row = {
            **meta,
            "query": name,
            "mode": mode,
            "repeat": repeat,
            "timed_out": True,
            "query_limit_seconds": limit,
            "measured_at": datetime.now(UTC).isoformat(),
        }
        append_result(out, row)
        print(f"{mode:4} #{repeat} {name:26} {limit}초 초과, 남은 반복 건너뜀")

    def record(name: str, mode: str, repeat: int) -> None:
        if (name, mode) in over_limit:
            return
        cold_ok = make_cold(config["service"], schema) if mode == "cold" else None
        if meta["official"] and mode == "cold" and not cold_ok:
            raise RuntimeError(
                "재시작·캐시 비우기 실패: 콜드 측정이 성립하지 않아 멈춥니다."
            )
        run = run_query(schema, sqls[name], limit)
        if run is None:
            record_over_limit(name, mode, repeat)
            return
        cost = query_cost_usd(run["client_seconds"], config["ec2_hourly_usd"])
        row = {
            **meta,
            "query": name,
            "mode": mode,
            "repeat": repeat,
            "cold_state_made": cold_ok,
            **run,
            "cost_usd": round(cost, 8),
            "measured_at": datetime.now(UTC).isoformat(),
        }
        append_result(out, row)
        rows.append(row)
        print(
            f"{mode:4} #{repeat} {name:26} {run['client_seconds']:8.3f}s  rows {run['result_rows']}"
        )

    for repeat, order in enumerate(
        round_orders(list(sqls), config["cold_repeats"], rng), 1
    ):
        for name in order:
            record(name, "cold", repeat)
    for _ in range(config["warm_warmup"]):
        for name in sqls:
            if run_query(schema, sqls[name], limit) is None:
                record_over_limit(name, "warm", 0)  # 0 = 웜업
    for repeat, order in enumerate(
        round_orders(list(sqls), config["warm_repeats"], rng), 1
    ):
        for name in order:
            record(name, "warm", repeat)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", default="silver_day")
    parser.add_argument("--scale", required=True, help="xs, s, m (대소문자 무관)")
    parser.add_argument("--pg-layout", required=True, choices=PG_LAYOUTS)
    parser.add_argument(
        "--queries",
        nargs="+",
        choices=QUERIES,
        default=QUERIES,
        help="실행할 쿼리 (L 정식 측정은 Q1·Q5·Q6만, ADR-033 결정 8)",
    )
    parser.add_argument(
        "--settings-id",
        choices=["tuned", "default"],
        default="tuned",
        help="tuned = ADR-028 설정(정식 비교용). default = PG 기본값, Q1 기록용 1회 (ADR-028 결정 1)",
    )
    parser.add_argument(
        "--official",
        action="store_true",
        help="정식 측정. 측정용 EC2에서만 되고 결과를 bench/results/에 쓴다",
    )
    args = parser.parse_args()
    scale = args.scale.lower()
    schema = f"{args.layout}_{scale}_{args.pg_layout}"
    config = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))

    if not schema_exists(schema):
        parser.error(
            f"스키마 {schema}가 없습니다. 먼저 실행하세요: python bench/pg_load.py "
            f"--layout {args.layout} --scale {scale} --pg-layout {args.pg_layout}"
        )
    version, settings, snapshots = server_info(schema, config["settings"])
    if args.official:
        problems = official_problems(
            platform.system(),
            instance_type(),
            config["instance_type"],
            git_info()["git_dirty"],
        )
        if args.settings_id == "tuned":
            problems += settings_problems(settings, config["settings"])
        if problems:
            parser.error("정식 측정을 할 수 없습니다: " + "; ".join(problems))

    names = [name for name in QUERIES if name in args.queries]
    sqls = {
        name: (QUERY_DIR / f"{name}.sql").read_text(encoding="utf-8") for name in names
    }
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    seed = random.SystemRandom().randrange(2**31)
    out_dir = RESULTS_DIR if args.official else DEV_RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"postgres_{schema}_{args.settings_id}_{run_id}.jsonl"

    meta = {
        "run_id": run_id,
        "engine": "postgres",
        "engine_version": version,
        "official": args.official,
        "hardware": f"EC2 {config['instance_type']}, {config['disk']}"
        if args.official
        else f"dev: {platform.system()} {platform.machine()}",
        "client": f"{platform.system()} {platform.release()}, Python {platform.python_version()}",
        "data_location": f"local postgres schema {schema} (loaded by bench/pg_load.py)",
        "pg_settings": settings,
        "pg_settings_id": args.settings_id,
        "iceberg_snapshot_id": snapshots,
        "layout_id": args.layout,
        "pg_layout": args.pg_layout,
        "scale": scale.upper(),
        "shuffle_seed": seed,
        "ec2_hourly_usd": config["ec2_hourly_usd"],
        "ec2_price_checked": config["ec2_price_checked"],
        **git_info(),
    }
    rows = measure(config, schema, sqls, meta, out, seed)
    print_summary(rows, names)
    print(f"\n결과: {out}")


if __name__ == "__main__":
    main()
