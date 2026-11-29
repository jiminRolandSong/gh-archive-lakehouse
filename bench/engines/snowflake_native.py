"""Snowflake 네이티브 기준값 측정 (3단계 1번, ADR-015 §4, CLAUDE.md §5).

**보관용 (2026-11-29, ADR-027): Snowflake 객체를 모두 지워서 다시 실행할 수 없다.**
결과는 bench/results/snowflake_native_M_20261128T063423Z.jsonl. 결과 해시 정규화
(result_fingerprint)는 4단계 다른 엔진 결과와 맞춰 볼 때 그대로 쓴다.

Snowflake를 지우기 전에 같은 데이터(7월 M)와 같은 쿼리(Q1~Q4)로 한 번만 잰다.
결과는 엔진 비교 표와 분리해 "이전 구조"로 표시한다.

- 읽는 테이블: GH_ARCHIVE.BENCH.SILVER_EVENTS / SILVER_PR_LABELS
  (bench/layouts/snowflake_native/ 01~03으로 만든 것)
- 결과 캐시를 끈다 (USE_CACHED_RESULT = FALSE).
- 콜드: 쿼리마다 웨어하우스를 멈췄다 켠다. 멈추면 웨어하우스의 로컬 디스크 캐시가 비워진다.
  실제로 비었는지는 결과 행의 percentage_scanned_from_cache로 확인한다.
- 웜: 웨어하우스를 켠 채로 쿼리마다 웜업 1회를 버리고 5회.
- 쿼리 순서는 라운드마다 섞는다.
- 시간은 Snowflake 서버 기록(QUERY_HISTORY)을 대표값으로 쓴다. 클라이언트에서 잰 시간
  (네트워크 포함)도 함께 남긴다.
- 비용 = 크레딧 × 시간. 콜드는 쿼리 하나가 웨어하우스를 단독으로 켜므로 60초 최소 과금을 적용한다.

사용법 (비용 발생, 사람이 실행):
    python bench/engines/snowflake_native.py --allow-cloud

접속 정보는 환경 변수로만 받는다 (코드와 결과 파일에 남기지 않는다):
    SNOWFLAKE_ACCOUNT, SNOWFLAKE_USER, SNOWFLAKE_ROLE(선택),
    SNOWFLAKE_AUTHENTICATOR(선택. 키 쌍 인증이면 SNOWFLAKE_JWT),
    SNOWFLAKE_PRIVATE_KEY_FILE(키 쌍 인증의 개인 키 경로. 저장소 밖에 둔다),
    SNOWFLAKE_PASSWORD(비밀번호 로그인일 때만)
"""

import argparse
import hashlib
import json
import os
import platform
import random
import statistics
import subprocess
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
QUERY_DIR = REPO_ROOT / "bench" / "queries" / "v1" / "snowflake"
CONFIG_PATH = REPO_ROOT / "bench" / "config" / "snowflake_native.toml"
RESULTS_DIR = REPO_ROOT / "bench" / "results"
QUERIES = [
    "q1_trending_repos",
    "q2_contributor_retention",
    "q3_language_trends",
    "q4_label_usage",
]


# ---------- 계산 (Snowflake 없이 테스트한다) ----------


def normalize_value(value) -> str:
    """결과 값 하나를 엔진과 상관없는 문자열로 바꾼다. null은 NULL, 날짜는 YYYY-MM-DD."""
    if value is None:
        return "NULL"
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def result_fingerprint(rows: list[tuple]) -> tuple[int, str]:
    """행 수와 '정렬 후 해시'를 낸다 (CLAUDE.md §5-7). 행 순서와 상관없이 같은 값이 나온다."""
    lines = sorted("|".join(normalize_value(v) for v in row) for row in rows)
    digest = hashlib.sha256("\n".join(lines).encode("utf-8")).hexdigest()
    return len(rows), digest


def billed_credits(
    elapsed_seconds: float,
    cold: bool,
    credits_per_hour: float,
    min_billed_seconds: int,
) -> float:
    """쿼리 하나의 크레딧. 콜드는 웨어하우스를 새로 켜므로 최소 과금 시간을 적용한다."""
    seconds = max(elapsed_seconds, min_billed_seconds) if cold else elapsed_seconds
    return seconds / 3600 * credits_per_hour


def round_orders(names: list[str], rounds: int, rng: random.Random) -> list[list[str]]:
    """라운드마다 쿼리 순서를 섞는다 (CLAUDE.md §5-6)."""
    orders = []
    for _ in range(rounds):
        order = list(names)
        rng.shuffle(order)
        orders.append(order)
    return orders


def summarize(values: list[float]) -> dict:
    return {
        "median": statistics.median(values),
        "min": min(values),
        "max": max(values),
    }


# ---------- Snowflake ----------


def load_private_key(path: Path):
    """암호 없는 PKCS#8 PEM 개인 키를 읽는다 (cryptography는 커넥터와 함께 설치된다)."""
    from cryptography.hazmat.primitives import serialization

    return serialization.load_pem_private_key(path.read_bytes(), password=None)


def connect():
    # CI에는 Snowflake 커넥터를 설치하지 않으므로, 실제로 접속할 때만 불러온다.
    import snowflake.connector

    options = {
        "account": os.environ["SNOWFLAKE_ACCOUNT"],
        "user": os.environ["SNOWFLAKE_USER"],
    }
    # 있는 것만 넘긴다.
    optional = {
        "role": "SNOWFLAKE_ROLE",
        "authenticator": "SNOWFLAKE_AUTHENTICATOR",
        "password": "SNOWFLAKE_PASSWORD",
    }
    for option, env_name in optional.items():
        if os.environ.get(env_name):
            options[option] = os.environ[env_name]
    # 키 쌍 인증: 개인 키 파일을 직접 읽어 넘긴다.
    # 커넥터 버전에 따라 private_key_file 옵션이 없어서, 모든 버전이 받는 키 객체로 준다.
    if os.environ.get("SNOWFLAKE_PRIVATE_KEY_FILE"):
        options["private_key"] = load_private_key(
            Path(os.environ["SNOWFLAKE_PRIVATE_KEY_FILE"])
        )
    return snowflake.connector.connect(**options)


def setup_session(cur, config: dict, run_id: str) -> None:
    cur.execute(f"use warehouse {config['warehouse']}")
    cur.execute(f"use schema {config['database']}.{config['schema']}")
    cur.execute("alter session set use_cached_result = false")
    cur.execute("alter session set timezone = 'UTC'")
    cur.execute(f"alter session set query_tag = 'bench:{run_id}'")


def warehouse_state(cur, warehouse: str) -> str:
    cur.execute(f"show warehouses like '{warehouse}'")
    columns = [c[0] for c in cur.description]
    return cur.fetchone()[columns.index("state")]


def wait_for_state(cur, warehouse: str, wanted: str, timeout: int = 300) -> None:
    deadline = time.monotonic() + timeout
    while warehouse_state(cur, warehouse) != wanted:
        if time.monotonic() > deadline:
            raise TimeoutError(f"{warehouse}가 {timeout}초 안에 {wanted}가 되지 않음")
        time.sleep(2)


def suspend_warehouse(cur, warehouse: str) -> None:
    if warehouse_state(cur, warehouse) != "SUSPENDED":
        cur.execute(f"alter warehouse {warehouse} suspend")
        wait_for_state(cur, warehouse, "SUSPENDED")


def resume_warehouse(cur, warehouse: str) -> None:
    if warehouse_state(cur, warehouse) != "STARTED":
        cur.execute(f"alter warehouse {warehouse} resume if suspended")
        wait_for_state(cur, warehouse, "STARTED")


def run_query(cur, sql: str) -> dict:
    started = time.perf_counter()
    cur.execute(sql)
    rows = cur.fetchall()
    client_seconds = time.perf_counter() - started
    row_count, result_hash = result_fingerprint(rows)
    return {
        "query_id": cur.sfqid,
        "client_seconds": round(client_seconds, 3),
        "result_rows": row_count,
        "result_hash": result_hash,
    }


TIMING_SQL = """
select
    total_elapsed_time,
    execution_time,
    compilation_time,
    queued_provisioning_time
from table(information_schema.query_history_by_session(result_limit => 100))
where query_id = %s
"""

# 스캔량·캐시·파티션은 INFORMATION_SCHEMA 쿼리 기록에 없다 (ACCOUNT_USAGE에만 있고 늦게 뜬다).
# 쿼리 직후에 바로 볼 수 있는 연산자 통계에서 테이블 스캔 연산자만 읽는다.
SCAN_SQL = """
select operator_statistics
from table(get_query_operator_stats(%s))
where operator_type = 'TableScan'
"""


def scan_stats(operators: list[dict]) -> dict:
    """테이블 스캔 연산자 통계를 합친다. 캐시 비율은 읽은 바이트로 가중 평균한다.

    percentage_scanned_from_cache는 Snowflake가 준 값을 그대로 쓴다 (콜드면 0이어야 한다).
    """
    total_bytes = 0
    cached_bytes = 0.0
    scanned = 0
    total = 0
    for stats in operators:
        io = stats.get("io", {})
        pruning = stats.get("pruning", {})
        nbytes = io.get("bytes_scanned", 0)
        total_bytes += nbytes
        cached_bytes += nbytes * io.get("percentage_scanned_from_cache", 0)
        scanned += pruning.get("partitions_scanned", 0)
        total += pruning.get("partitions_total", 0)
    return {
        "bytes_scanned": total_bytes,
        "percentage_scanned_from_cache": cached_bytes / total_bytes
        if total_bytes
        else 0,
        "partitions_scanned": scanned,
        "partitions_total": total,
        "table_scans": len(operators),
    }


def query_metrics(cur, query_id: str) -> dict:
    """Snowflake가 기록한 실행 시간과 스캔량. 기록이 늦게 뜰 수 있어 몇 번 다시 본다."""
    for _ in range(10):
        cur.execute(TIMING_SQL, (query_id,))
        row = cur.fetchone()
        if row is not None:
            break
        time.sleep(1)
    else:
        raise RuntimeError(f"QUERY_HISTORY에서 {query_id}를 찾지 못함")

    # 시간 칸은 밀리초로 온다. 초로 바꾼다.
    names = ["total_elapsed", "execution", "compilation", "queued_provisioning"]
    metrics = {
        f"{name}_seconds": ms / 1000 for name, ms in zip(names, row, strict=True)
    }

    cur.execute(SCAN_SQL, (query_id,))
    # VARIANT 칸은 JSON 문자열로 온다.
    operators = [json.loads(r[0]) for r in cur.fetchall()]
    return {**metrics, **scan_stats(operators)}


# ---------- 기록 ----------


def git_info() -> dict:
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.strip()
    return {"git_sha": sha, "git_dirty": bool(dirty)}


def base_metadata(cur, config: dict, run_id: str, seed: int) -> dict:
    """결과 행마다 붙는 공통 칸 (CLAUDE.md §5-3)."""
    cur.execute("select current_version()")
    version = cur.fetchone()[0]
    return {
        "run_id": run_id,
        "engine": "snowflake_native",
        "engine_version": version,
        "hardware": f"Snowflake warehouse {config['warehouse_size']}",
        "client": f"{platform.system()} {platform.release()}, Python {platform.python_version()}",
        "data_location": f"snowflake:{config['database']}.{config['schema']}",
        "iceberg_snapshot_id": None,  # Iceberg가 아닌 네이티브 테이블
        "layout_id": "snowflake_native",
        "scale": config["scale"],
        "shuffle_seed": seed,
        "credits_per_hour": config["credits_per_hour"],
        "credit_price_usd": config["credit_price_usd"],
        **git_info(),
    }


def append_result(path: Path, row: dict) -> None:
    # 추가만 한다 (CLAUDE.md §5-2). 중간에 멈춰도 그때까지의 결과가 남는다.
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")


# ---------- 측정 ----------


def measure_one(cur, config, meta, sql, name, mode, repeat, cold) -> dict:
    run = run_query(cur, sql)
    metrics = query_metrics(cur, run["query_id"])
    credits = billed_credits(
        metrics["total_elapsed_seconds"],
        cold,
        config["credits_per_hour"],
        config["min_billed_seconds"],
    )
    return {
        **meta,
        "query": name,
        "mode": mode,
        "repeat": repeat,
        **run,
        **metrics,
        "credits": round(credits, 6),
        "cost_usd": round(credits * config["credit_price_usd"], 6),
        "measured_at": datetime.now(UTC).isoformat(),
    }


def measure(cur, config: dict, sqls: dict, meta: dict, out: Path, seed: int) -> list:
    rng = random.Random(seed)
    warehouse = config["warehouse"]
    rows = []

    def record(row: dict) -> None:
        append_result(out, row)
        rows.append(row)
        print(
            f"{row['mode']:4} #{row['repeat']} {row['query']:26} "
            f"{row['total_elapsed_seconds']:7.3f}s  "
            f"cache {row['percentage_scanned_from_cache']:.3f}  "
            f"scan {row['bytes_scanned'] / 1e6:.0f}MB  rows {row['result_rows']}"
        )

    # 콜드: 쿼리마다 웨어하우스를 멈췄다 켠다.
    for repeat, order in enumerate(
        round_orders(QUERIES, config["cold_repeats"], rng), 1
    ):
        for name in order:
            suspend_warehouse(cur, warehouse)
            resume_warehouse(cur, warehouse)
            record(
                measure_one(cur, config, meta, sqls[name], name, "cold", repeat, True)
            )

    # 웜: 켜 둔 채로 쿼리마다 웜업을 버리고 반복한다.
    resume_warehouse(cur, warehouse)
    for _ in range(config["warm_warmup"]):
        for name in QUERIES:
            run_query(cur, sqls[name])
    for repeat, order in enumerate(
        round_orders(QUERIES, config["warm_repeats"], rng), 1
    ):
        for name in order:
            record(
                measure_one(cur, config, meta, sqls[name], name, "warm", repeat, False)
            )

    suspend_warehouse(cur, warehouse)
    return rows


def print_summary(rows: list[dict]) -> None:
    print("\n쿼리 / 모드: 서버 시간 중앙값(최소~최대), 결과 해시 개수")
    for name in QUERIES:
        for mode in ["cold", "warm"]:
            picked = [r for r in rows if r["query"] == name and r["mode"] == mode]
            s = summarize([r["total_elapsed_seconds"] for r in picked])
            hashes = {r["result_hash"] for r in picked}
            print(
                f"{name:26} {mode:4} {s['median']:.3f}s "
                f"({s['min']:.3f}~{s['max']:.3f}), 해시 {len(hashes)}개"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--allow-cloud",
        action="store_true",
        help="Snowflake 비용이 드는 실행을 허용한다 (CLAUDE.md §6)",
    )
    args = parser.parse_args()
    if not args.allow_cloud:
        parser.error("Snowflake 크레딧이 듭니다. 실행하려면 --allow-cloud를 붙이세요.")

    config = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    if config["credit_price_usd"] <= 0:
        parser.error(f"{CONFIG_PATH.name}의 credit_price_usd를 먼저 채우세요.")
    sqls = {
        name: (QUERY_DIR / f"{name}.sql").read_text(encoding="utf-8")
        for name in QUERIES
    }
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    seed = random.SystemRandom().randrange(2**31)
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    out = RESULTS_DIR / f"snowflake_native_{config['scale']}_{run_id}.jsonl"

    conn = connect()
    try:
        cur = conn.cursor()
        setup_session(cur, config, run_id)
        meta = base_metadata(cur, config, run_id, seed)
        rows = measure(cur, config, sqls, meta, out, seed)
    finally:
        conn.close()

    print_summary(rows)
    print(f"\n결과: {out.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
