"""Athena 벤치마크 실행기 (4단계, CLAUDE.md §5·§6, ADR-010·017·029).

규모별 고정 테이블(Glue DB gh_archive_bench_<레이아웃>_<규모>)을 S3에서 바로 읽는다.
- 비용이 드는 실행이라 --allow-cloud 없이는 실행되지 않는다 (CLAUDE.md §6).
- 결과 재사용(Reuse query results)은 요청마다 명시적으로 끈다 (CLAUDE.md §5-4, bench/CACHES.md).
- 사용자가 비울 수 있는 데이터 캐시가 없어 콜드·웜을 같은 방법으로 실행하고 차이는 기록만 한다.
  웜은 쿼리마다 웜업 1회를 버린다. 쿼리 순서는 라운드마다 섞는다.
- 클라이언트 시간(시작 요청 ~ 결과 받기 끝)과 Athena가 보고하는 시간·스캔 바이트를 함께 남긴다.
- 비용 = 스캔 바이트(MB 올림, 최소 10MB) × TB당 요금.
- Athena는 결과 값을 모두 문자열로 돌려준다. 정수·날짜는 문자열로 바꿔도 DuckDB 결과와 같은
  해시가 나온다 (common.normalize_value).

정식 측정(--official)은 측정용 EC2(m7i.xlarge, 같은 리전)에서만 되고 결과는 bench/results/에 쓴다.

사용법 (비용 발생, 사람이 실행):
    python bench/engines/athena_engine.py --layout silver_day --scale s --allow-cloud
    make bench ENGINE=athena LAYOUT=silver_day SCALE=m ARGS="--allow-cloud --official"
"""

import argparse
import json
import math
import platform
import random
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from common import (
    REPO_ROOT,
    append_result,
    git_info,
    result_fingerprint,
    round_orders,
    summarize,
)

QUERY_DIR = REPO_ROOT / "bench" / "queries" / "v1" / "athena"
CONFIG_PATH = REPO_ROOT / "bench" / "config" / "athena.toml"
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
DMI_PRODUCT_NAME = Path("/sys/devices/virtual/dmi/id/product_name")


# ---------- 계산 (AWS 없이 테스트한다) ----------


def query_cost_usd(
    scanned_bytes: int, price_per_tb: float, min_billed_mb: int
) -> float:
    """스캔 바이트를 MB 단위로 올리고 최소 과금을 적용한 비용 (CLAUDE.md §5-11)."""
    billed_mb = max(math.ceil(scanned_bytes / 1024**2), min_billed_mb)
    return billed_mb * 1024**2 / 1024**4 * price_per_tb


def rows_from_pages(pages: list[dict]) -> list[tuple]:
    """GetQueryResults 응답 페이지들 → 행 목록. 첫 페이지의 첫 행은 칸 이름이라 뺀다.

    값이 null이면 Athena는 VarCharValue를 주지 않는다 → None.
    """
    rows = []
    for index, page in enumerate(pages):
        page_rows = page["ResultSet"]["Rows"]
        if index == 0:
            page_rows = page_rows[1:]
        for row in page_rows:
            rows.append(tuple(cell.get("VarCharValue") for cell in row["Data"]))
    return rows


def execution_metrics(execution: dict) -> dict:
    """GetQueryExecution 응답에서 시간(초)과 스캔 바이트를 꺼낸다."""
    stats = execution["Statistics"]
    names = {
        "EngineExecutionTimeInMillis": "engine_seconds",
        "TotalExecutionTimeInMillis": "total_seconds",
        "QueryQueueTimeInMillis": "queue_seconds",
        "QueryPlanningTimeInMillis": "planning_seconds",
        "ServiceProcessingTimeInMillis": "service_processing_seconds",
    }
    metrics = {new: stats.get(old, 0) / 1000 for old, new in names.items()}
    metrics["bytes_scanned"] = stats.get("DataScannedInBytes", 0)
    metrics["result_reused"] = stats.get("ResultReuseInformation", {}).get(
        "ReusedPreviousResult", False
    )
    return metrics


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


# ---------- Athena ----------


def run_query(athena, config: dict, sql: str, database: str) -> dict:
    """쿼리 하나를 실행하고 결과를 받는다. 결과 재사용은 끈다."""
    started = time.perf_counter()
    query_id = athena.start_query_execution(
        QueryString=sql,
        QueryExecutionContext={"Catalog": "AwsDataCatalog", "Database": database},
        WorkGroup=config["workgroup"],
        ResultReuseConfiguration={"ResultReuseByAgeConfiguration": {"Enabled": False}},
    )["QueryExecutionId"]
    while True:
        execution = athena.get_query_execution(QueryExecutionId=query_id)[
            "QueryExecution"
        ]
        state = execution["Status"]["State"]
        if state == "SUCCEEDED":
            break
        if state in ("FAILED", "CANCELLED"):
            reason = execution["Status"].get("StateChangeReason", "")
            raise RuntimeError(f"Athena 쿼리 {query_id} {state}: {reason}")
        time.sleep(config["poll_seconds"])
    paginator = athena.get_paginator("get_query_results")
    pages = list(paginator.paginate(QueryExecutionId=query_id))
    client_seconds = time.perf_counter() - started

    metrics = execution_metrics(execution)
    if metrics["result_reused"]:
        raise RuntimeError(f"결과 재사용이 일어남 ({query_id}). 측정이 무효다.")
    row_count, result_hash = result_fingerprint(rows_from_pages(pages))
    return {
        "query_id": query_id,
        "client_seconds": round(client_seconds, 3),
        "result_rows": row_count,
        "result_hash": result_hash,
        **metrics,
    }


def snapshot_ids(glue, s3, database: str) -> dict:
    """Glue가 가리키는 현재 메타데이터 파일에서 테이블별 스냅샷 ID를 읽는다."""
    ids = {}
    for table in TABLES:
        parameters = glue.get_table(DatabaseName=database, Name=table)["Table"][
            "Parameters"
        ]
        location = urlparse(parameters["metadata_location"])
        body = s3.get_object(Bucket=location.netloc, Key=location.path.lstrip("/"))[
            "Body"
        ]
        ids[table] = json.loads(body.read())["current-snapshot-id"]
    return ids


def engine_version(athena, workgroup: str) -> str:
    config = athena.get_work_group(WorkGroup=workgroup)["WorkGroup"]["Configuration"]
    return config["EngineVersion"]["EffectiveEngineVersion"]


def instance_type() -> str | None:
    if DMI_PRODUCT_NAME.exists():
        return DMI_PRODUCT_NAME.read_text(encoding="utf-8").strip()
    return None


def base_metadata(
    config, layout, scale, version, snapshots, official, run_id, seed
) -> dict:
    """결과 행마다 붙는 공통 칸 (CLAUDE.md §5-3). 버킷 이름(계정 ID)은 남기지 않는다."""
    client = "EC2 " + config["instance_type"] if official else "dev"
    return {
        "run_id": run_id,
        "engine": "athena",
        "engine_version": version,
        "official": official,
        "hardware": f"Athena serverless, workgroup {config['workgroup']} (client: {client})",
        "client": f"{platform.system()} {platform.release()}, Python {platform.python_version()}",
        "data_location": f"s3 {config['region']} (gh_archive_bench_{layout}_{scale})",
        "iceberg_snapshot_id": snapshots,
        "layout_id": layout,
        "scale": scale.upper(),
        "shuffle_seed": seed,
        "price_per_tb_usd": config["price_per_tb_usd"],
        "price_checked": config["price_checked"],
        **git_info(),
    }


# ---------- 측정 ----------


def measure(athena, config, sqls, database, meta, out: Path, seed: int) -> list[dict]:
    rng = random.Random(seed)
    rows = []

    def record(name: str, mode: str, repeat: int) -> None:
        run = run_query(athena, config, sqls[name], database)
        cost = query_cost_usd(
            run["bytes_scanned"], config["price_per_tb_usd"], config["min_billed_mb"]
        )
        row = {
            **meta,
            "query": name,
            "mode": mode,
            "repeat": repeat,
            **run,
            "cost_usd": round(cost, 8),
            "measured_at": datetime.now(UTC).isoformat(),
        }
        append_result(out, row)
        rows.append(row)
        print(
            f"{mode:4} #{repeat} {name:26} {run['client_seconds']:8.3f}s  "
            f"engine {run['engine_seconds']:7.3f}s  "
            f"scan {run['bytes_scanned'] / 1e6:8.1f}MB  rows {run['result_rows']}"
        )

    for repeat, order in enumerate(
        round_orders(QUERIES, config["cold_repeats"], rng), 1
    ):
        for name in order:
            record(name, "cold", repeat)
    for _ in range(config["warm_warmup"]):
        for name in QUERIES:
            run_query(athena, config, sqls[name], database)
    for repeat, order in enumerate(
        round_orders(QUERIES, config["warm_repeats"], rng), 1
    ):
        for name in order:
            record(name, "warm", repeat)
    return rows


def print_summary(rows: list[dict]) -> None:
    print("\n쿼리 / 모드: 클라이언트 시간 중앙값(최소~최대), 스캔 MB, 결과 해시 개수")
    for name in QUERIES:
        for mode in ["cold", "warm"]:
            picked = [r for r in rows if r["query"] == name and r["mode"] == mode]
            s = summarize([r["client_seconds"] for r in picked])
            hashes = {r["result_hash"] for r in picked}
            print(
                f"{name:26} {mode:4} {s['median']:.3f}s ({s['min']:.3f}~{s['max']:.3f}), "
                f"scan {picked[0]['bytes_scanned'] / 1e6:.1f}MB, 해시 {len(hashes)}개"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layout", default="silver_day")
    parser.add_argument("--scale", required=True, help="xs, s, m (대소문자 무관)")
    parser.add_argument(
        "--allow-cloud",
        action="store_true",
        help="Athena 비용이 드는 실행을 허용한다 (CLAUDE.md §6)",
    )
    parser.add_argument(
        "--official",
        action="store_true",
        help="정식 측정. 측정용 EC2에서만 되고 결과를 bench/results/에 쓴다",
    )
    args = parser.parse_args()
    if not args.allow_cloud:
        parser.error("Athena 비용이 듭니다. 실행하려면 --allow-cloud를 붙이세요.")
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

    # 실제로 실행할 때만 불러온다 (테스트·CI에는 계산 함수만 필요하다).
    import boto3

    athena = boto3.client("athena", region_name=config["region"])
    glue = boto3.client("glue", region_name=config["region"])
    s3 = boto3.client("s3", region_name=config["region"])

    database = f"gh_archive_bench_{args.layout}_{scale}"
    sqls = {
        name: (QUERY_DIR / f"{name}.sql").read_text(encoding="utf-8")
        for name in QUERIES
    }
    run_id = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    seed = random.SystemRandom().randrange(2**31)
    out_dir = RESULTS_DIR if args.official else DEV_RESULTS_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"athena_{args.layout}_{scale}_{run_id}.jsonl"

    meta = base_metadata(
        config,
        args.layout,
        scale,
        engine_version(athena, config["workgroup"]),
        snapshot_ids(glue, s3, database),
        args.official,
        run_id,
        seed,
    )
    rows = measure(athena, config, sqls, database, meta, out, seed)
    print_summary(rows)
    print(f"\n결과: {out}")


if __name__ == "__main__":
    main()
