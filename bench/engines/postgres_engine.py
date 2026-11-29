"""PostgreSQL 벤치마크 실행기 (4단계, CLAUDE.md §5-12, ADR-008·010·015·028·029).

bench/pg_load.py로 적재한 스키마(<레이아웃>_<규모>_<heap|index>)를 search_path로 골라 읽는다.
- 측정 한 번 = 새 접속 하나. 서버는 계속 켜져 있으므로 공유 버퍼는 측정 사이에 남는다.
- 콜드: PostgreSQL 서비스 재시작(공유 버퍼 비우기) + OS 페이지 캐시 비우기 (bench/CACHES.md, Linux만).
  웜: 그대로 실행, 쿼리마다 웜업 1회를 버린다. 쿼리 순서는 라운드마다 섞는다. 결과 캐시 기능은 없다.
- 시간은 쿼리 실행과 결과 받기만 잰다 (접속, search_path 설정은 뺀다).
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
    REPO_ROOT,
    append_result,
    git_info,
    result_fingerprint,
    round_orders,
    summarize,
)

QUERY_DIR = REPO_ROOT / "bench" / "queries" / "v1" / "postgres"
CONFIG_PATH = REPO_ROOT / "bench" / "config" / "postgres.toml"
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
PG_LAYOUTS = ["heap", "index"]
DMI_PRODUCT_NAME = Path("/sys/devices/virtual/dmi/id/product_name")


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


# ---------- PostgreSQL ----------


def connect(schema: str):
    import psycopg
    from psycopg import sql

    conn = psycopg.connect(autocommit=True)
    conn.execute(sql.SQL("set search_path to {}").format(sql.Identifier(schema)))
    return conn


def run_query(schema: str, sql_text: str) -> dict:
    """새 접속에서 쿼리 하나를 실행하고 시간과 결과 해시를 돌려준다."""
    with connect(schema) as conn:
        started = time.perf_counter()
        rows = conn.execute(sql_text).fetchall()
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


def instance_type() -> str | None:
    if DMI_PRODUCT_NAME.exists():
        return DMI_PRODUCT_NAME.read_text(encoding="utf-8").strip()
    return None


# ---------- 측정 ----------


def measure(config, schema, sqls, meta, out: Path, seed: int) -> list[dict]:
    rng = random.Random(seed)
    rows = []

    def record(name: str, mode: str, repeat: int) -> None:
        cold_ok = make_cold(config["service"], schema) if mode == "cold" else None
        if meta["official"] and mode == "cold" and not cold_ok:
            raise RuntimeError(
                "재시작·캐시 비우기 실패: 콜드 측정이 성립하지 않아 멈춥니다."
            )
        run = run_query(schema, sqls[name])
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
            run_query(schema, sqls[name])
    for repeat, order in enumerate(
        round_orders(list(sqls), config["warm_repeats"], rng), 1
    ):
        for name in order:
            record(name, "warm", repeat)
    return rows


def print_summary(rows: list[dict], names: list[str]) -> None:
    print("\n쿼리 / 모드: 중앙값(최소~최대), 결과 해시 개수")
    for name in names:
        for mode in ["cold", "warm"]:
            picked = [r for r in rows if r["query"] == name and r["mode"] == mode]
            s = summarize([r["client_seconds"] for r in picked])
            hashes = {r["result_hash"] for r in picked}
            print(
                f"{name:26} {mode:4} {s['median']:.3f}s "
                f"({s['min']:.3f}~{s['max']:.3f}), 해시 {len(hashes)}개"
            )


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
        help="실행할 쿼리 (1차 정식 측정은 Q1~Q3, ADR-015)",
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
        ) + settings_problems(settings, config["settings"])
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
    out = out_dir / f"postgres_{schema}_{run_id}.jsonl"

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
