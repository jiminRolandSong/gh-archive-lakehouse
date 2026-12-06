"""5단계 변형 테이블을 SQL 파일 순서대로 한 번에 만든다 (ADR-031). Athena 콘솔에서 문을 하나씩 실행하는 대신 쓴다.

bench/layouts/<레이아웃>/<규모>.sql의 문을 위에서부터 차례로 실행하고, 결과를 화면에 찍고
data/layout_records/<레이아웃>_<규모>_<시각>.jsonl에 남긴다 (README "만든 기록" 표를 채우는 근거).
- 버킷 이름(<LAKE_BUCKET>)은 Glue에서 silver_day_<규모>.silver_events의 위치를 읽어 채운다.
  CTAS·CREATE TABLE의 location은 Athena 실행 파라미터로 넘길 수 없어서(테이블 속성은 바인딩되지 않음)
  이 자리 하나만 글자를 바꿔 넣는다. 그 밖의 SQL은 파일 그대로다.
- silver_hourly: 빈 테이블(1/4)을 만든 뒤 insert_hourly.insert_all로 1시간 구간을 모두 넣고 2/4부터 이어 간다.
- OPTIMIZE(bronze_day 3/5): 바로 앞 파일 수 확인에서 파일이 2개 이상인 파티션이 있을 때만 실행하고,
  실행했으면 파일 수 확인을 한 번 더 한다. 파티션마다 파일이 1개면 건너뛴다 (테이블을 바꾸지 않는다).
- 행 수 확인(이름이 _events로 끝나는 칸만 있는 결과)의 값이 서로 다르면 멈춘다.
- 결과 재사용은 끈다. 기록 파일에는 SQL 본문·파일 경로·버킷 이름을 남기지 않는다.

Athena 비용이 드는 실행이라 --allow-cloud 없이는 실행되지 않는다 (CLAUDE.md §6). 사람이 실행한다.

사용법 (비용 발생):
    python bench/make_layout_tables.py --layouts silver_hourly --scales s m --allow-cloud
    python bench/make_layout_tables.py --layouts bronze_day --scales xs s m --allow-cloud
"""

import argparse
import json
import re
import time
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

from insert_hourly import current_metadata, insert_all, table_is_empty

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "bench" / "config" / "athena.toml"
LAYOUTS_DIR = REPO_ROOT / "bench" / "layouts"
RECORDS_DIR = REPO_ROOT / "data" / "layout_records"
# 이 스크립트로 만드는 레이아웃 (silver_day는 ADR-029 절차대로 이미 만들었다)
VARIANT_LAYOUTS = ["silver_nopart", "silver_hourly", "bronze_day"]
SCALES = ["xs", "s", "m"]
POLL_SECONDS = 1.0


# ---------- 계산 (AWS 없이 테스트한다) ----------


def split_statements(text: str) -> list[str]:
    """SQL 파일을 문 단위로 나눈다. 문은 줄 끝의 ;로 끝난다 (bench/layouts의 SQL 규칙).

    주석만 있는 조각(설명, '여기서 터미널' 안내)은 버린다. 문 앞의 주석은 문에 붙여 둔다.
    """
    statements = []
    current = []
    for line in text.splitlines():
        current.append(line)
        if line.rstrip().endswith(";"):
            statements.append("\n".join(current).strip().removesuffix(";"))
            current = []
    statements.append("\n".join(current).strip())
    return [s for s in statements if first_keyword(s)]


def first_keyword(statement: str) -> str:
    """주석을 뺀 첫 단어(소문자). 주석뿐이면 빈 문자열."""
    for line in statement.splitlines():
        code = line.strip()
        if code and not code.startswith("--"):
            return code.split()[0].lower()
    return ""


def step_label(statement: str) -> str:
    """문 앞 주석의 '-- 1/4 ...' 같은 단계 이름. 없으면 첫 줄."""
    for line in statement.splitlines():
        if re.match(r"-- \d+/\d+ ", line):
            return line.removeprefix("-- ").strip()
    return statement.splitlines()[0]


def is_row_count_check(columns: list[str]) -> bool:
    """행 수 확인 결과인가: 칸이 2개 이상이고 모두 _events로 끝난다 (예: hourly_events, silver_day_events)."""
    return len(columns) >= 2 and all(c.endswith("_events") for c in columns)


def max_files_per_partition(columns: list[str], rows: list[list]) -> int:
    """파일 수 확인 결과에서 파티션 하나의 가장 많은 data_files. 그런 칸이 없으면 0."""
    if "data_files" not in columns:
        return 0
    index = columns.index("data_files")
    return max((int(row[index]) for row in rows), default=0)


def bucket_from_location(location: str) -> str:
    parsed = urlparse(location)
    if parsed.scheme != "s3":
        raise ValueError(f"s3:// 위치가 아니다: {location}")
    return parsed.netloc


# ---------- AWS ----------


def run_statement(athena, workgroup: str, sql: str) -> dict:
    """문 하나를 실행하고 결과 칸·행(문자열)과 스캔 바이트를 돌려준다. 실패하면 멈춘다."""
    query_id = athena.start_query_execution(
        QueryString=sql,
        WorkGroup=workgroup,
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
            raise SystemExit(f"Athena 쿼리 {query_id} {state}: {reason}")
        time.sleep(POLL_SECONDS)

    columns, rows = [], []
    if execution.get("StatementType") == "DML":  # SELECT만 결과 행이 있다
        pages = athena.get_paginator("get_query_results").paginate(
            QueryExecutionId=query_id
        )
        for index, page in enumerate(pages):
            page_rows = page["ResultSet"]["Rows"]
            if index == 0:
                columns = [c.get("VarCharValue") for c in page_rows[0]["Data"]]
                page_rows = page_rows[1:]
            rows.extend([c.get("VarCharValue") for c in r["Data"]] for r in page_rows)
    stats = execution["Statistics"]
    return {
        "query_id": query_id,
        "seconds": stats.get("TotalExecutionTimeInMillis", 0) / 1000,
        "bytes_scanned": stats.get("DataScannedInBytes", 0),
        "columns": columns,
        "rows": rows,
    }


def lake_bucket(glue, scale: str) -> str:
    """silver_day_<규모>.silver_events의 위치에서 lake 버킷 이름을 읽는다."""
    table = glue.get_table(
        DatabaseName=f"gh_archive_bench_silver_day_{scale}", Name="silver_events"
    )["Table"]
    return bucket_from_location(table["StorageDescriptor"]["Location"])


def print_result(label: str, run: dict) -> None:
    seconds = "" if run["seconds"] is None else f"{run['seconds']:.1f}초, "
    print(f"\n[{label}] {seconds}스캔 {run['bytes_scanned'] / 1024**2:.1f}MB")
    if run["columns"]:
        print("  " + " | ".join(run["columns"]))
        for row in run["rows"]:
            print("  " + " | ".join("NULL" if v is None else v for v in row))


def insert_hours(clients, config, scale: str, record) -> None:
    """silver_hourly 빈 테이블(1/4) 바로 뒤: 비어 있는지 확인하고 1시간 구간을 모두 넣는다."""
    athena, glue, s3 = clients
    database = f"gh_archive_bench_silver_hourly_{scale}"
    if not table_is_empty(current_metadata(glue, s3, database, "silver_events")):
        raise SystemExit(f"{database}.silver_events가 비어 있지 않다. 멈춘다.")
    total_bytes = insert_all(athena, config["workgroup"], scale)
    summary = {"query_id": None, "seconds": None, "bytes_scanned": total_bytes}
    record("INSERT 1시간 구간 전체", {**summary, "columns": [], "rows": []})


def make_table(clients, config, layout: str, scale: str) -> Path:
    """레이아웃·규모 하나를 SQL 파일 순서대로 만들고 기록 파일 경로를 돌려준다."""
    athena, glue, _ = clients
    text = (LAYOUTS_DIR / layout / f"{scale}.sql").read_text(encoding="utf-8")
    text = text.replace("<LAKE_BUCKET>", lake_bucket(glue, scale))
    RECORDS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    out = RECORDS_DIR / f"{layout}_{scale}_{stamp}.jsonl"
    print(f"\n===== {layout} {scale.upper()} =====")

    def record(label: str, run: dict) -> None:
        print_result(label, run)
        row = {"layout": layout, "scale": scale.upper(), "step": label, **run}
        row["recorded_at"] = stamp
        with out.open("a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    last_files_check = None  # 바로 앞 파일 수 확인: {"label", "sql", "run"}
    for statement in split_statements(text):
        keyword = first_keyword(statement)
        label = step_label(statement)

        if keyword == "optimize":
            files = last_files_check["run"] if last_files_check else None
            if (
                files is None
                or max_files_per_partition(files["columns"], files["rows"]) <= 1
            ):
                print(f"\n[{label}] 파티션마다 파일 1개라 건너뜀")
                continue
            record(label, run_statement(athena, config["workgroup"], statement))
            again = run_statement(athena, config["workgroup"], last_files_check["sql"])
            record(last_files_check["label"] + " (OPTIMIZE 뒤 다시)", again)
            continue

        run = run_statement(athena, config["workgroup"], statement)
        record(label, run)
        if "data_files" in run["columns"]:
            last_files_check = {"label": label, "sql": statement, "run": run}
        if is_row_count_check(run["columns"]) and len(set(run["rows"][0])) != 1:
            raise SystemExit(f"행 수가 다르다: {run['rows'][0]}. 멈춘다 ({out}).")

        if layout == "silver_hourly" and keyword == "create":
            insert_hours(clients, config, scale, record)
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--layouts", nargs="+", required=True, choices=VARIANT_LAYOUTS)
    parser.add_argument("--scales", nargs="+", required=True, choices=SCALES)
    parser.add_argument(
        "--allow-cloud",
        action="store_true",
        help="Athena 비용이 드는 실행임을 확인한다 (CLAUDE.md §6)",
    )
    args = parser.parse_args()
    if not args.allow_cloud:
        parser.error("Athena 비용이 든다. --allow-cloud를 붙여 실행한다.")

    import boto3

    config = tomllib.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    clients = tuple(
        boto3.client(name, region_name=config["region"])
        for name in ("athena", "glue", "s3")
    )
    outputs = [
        make_table(clients, config, layout, scale)
        for layout in args.layouts
        for scale in args.scales
    ]
    print("\n기록 파일:")
    for out in outputs:
        print(f"  {out}")


if __name__ == "__main__":
    main()
