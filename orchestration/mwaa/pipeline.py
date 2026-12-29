"""매일 작업 (MWAA Serverless, ADR-003, ADR-024).

daily.yaml의 PythonOperator가 부르는 함수 네 개. dbt_build 뒤에 나머지 셋이 나란히 돈다.
- dbt_build:         번들한 dbt-athena로 `dbt build` (raw → bronze → silver 하루 교체, gold 90일 재계산)
- maintain_tables:   하루씩 쌓는 Iceberg 테이블에 VACUUM (7일보다 오래된 스냅샷과 안 쓰는 파일 정리)
- generate_insights: gold 마트 → Claude API → S3 JSON (insights_generator.py, ADR-025)
- export_gold:       Streamlit이 읽을 gold 마트 파일 → S3 JSON (ADR-026)

처리 날짜: 실행이 예정된 날(UTC)의 전날 하루. 손으로 다른 날을 돌릴 때는
실행 매개변수 START_DAY / END_DAY(YYYY-MM-DD)를 준다 (README.md).

dbt는 작업 프로세스 안에서 import하지 않고 하위 프로세스로 실행한다 (스파이크 #1):
사전 설치된 protobuf 4.x가 dbt-core 1.12(protobuf 6 이상)와 맞지 않는다.
하위 프로세스에 PYTHONPATH=dbt_lib 를 주면 번들이 site-packages보다 먼저 잡힌다.
"""

import datetime as dt
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time

CODE_DIR = os.path.dirname(os.path.abspath(__file__))
LIB_DIR = os.path.join(CODE_DIR, "dbt_lib")
PROJECT_SRC = os.path.join(CODE_DIR, "dbt_project")
REGION = os.environ.get("AWS_REGION", "us-east-1")
WORKGROUP = "gh-archive"

# /tmp는 쓰기가 거부된다 (스파이크). 쓸 수 있는 곳을 순서대로 찾는다.
WRITABLE_CANDIDATES = ["/var/tmp", "/dev/shm", os.environ.get("TMPDIR"), "/tmp"]

# 하루씩 DELETE + append로 쌓는 테이블 (ADR-022). gold 마트는 매일 새로 만들어 대상이 아니다.
INCREMENTAL_TABLES = [
    "gh_archive_bronze.bronze_events",
    "gh_archive_silver.silver_events",
    "gh_archive_silver.silver_pr_labels",
]
SNAPSHOT_RETENTION_SECONDS = 7 * 24 * 3600  # ADR-007 §4

DBT_ENTRY = (
    "import sys\n"
    "from dbt.cli.main import dbtRunner\n"
    "res = dbtRunner().invoke(sys.argv[1:])\n"
    "sys.exit(0 if res.success else 1)\n"
)


# ---------- 처리 날짜 ----------


def _parse_day(value: str) -> dt.date:
    return dt.date.fromisoformat(value.strip())


def run_days(context: dict, environ: dict | None = None) -> tuple[dt.date, dt.date]:
    """처리할 날짜 범위 (둘 다 포함).

    1. 실행 매개변수 START_DAY(/END_DAY)가 있으면 그 범위 (빈 문자열은 없는 것으로 본다)
    2. 없으면 실행 예정 시각(run_after, 없으면 logical_date, 없으면 지금)의 전날 하루
       예약 실행 2026-11-29 03:30 → 2026-11-28. 재시도해도 같은 실행이라 날짜가 같다.
    """
    environ = os.environ if environ is None else environ
    dag_run = context.get("dag_run")
    # 실행 매개변수(start-workflow-run --override-parameters)가 어디로 오는지 문서가 분명하지 않다
    # (첫 시험에서 dag_run.conf와 환경 변수에는 없었다). Airflow params(daily.yaml에 선언),
    # dag_run.conf, 환경 변수 순서로 찾는다.
    sources = [
        ("params", context.get("params") or {}),
        ("conf", (getattr(dag_run, "conf", None) or {}) if dag_run is not None else {}),
        ("env", environ),
    ]
    # 어디로 왔는지 확인할 수 있게 키 이름만 남긴다 (값과 환경 변수는 남기지 않는다)
    print(
        f"PIPELINE_PARAM_KEYS params={sorted(sources[0][1])} conf={sorted(sources[1][1])}",
        flush=True,
    )
    start = end = None
    for name, values in sources:
        if values.get("START_DAY"):
            start, end = values.get("START_DAY"), values.get("END_DAY")
            print(f"PIPELINE_RUN_DAYS_FROM {name}", flush=True)
            break
    if start:
        start_day = _parse_day(start)
        end_day = _parse_day(end) if end else start_day
    else:
        anchor = None
        if dag_run is not None:
            anchor = getattr(dag_run, "run_after", None)
        anchor = anchor or context.get("logical_date") or dt.datetime.now(dt.UTC)
        start_day = end_day = (anchor - dt.timedelta(days=1)).date()
    if end_day < start_day:
        raise ValueError(f"END_DAY({end_day}) is before START_DAY({start_day})")
    if (end_day - start_day).days > 31:
        # 작업 제한 시간 1시간 안에 끝나지 않는다. 긴 백필은 노트북에서 한다 (README.md).
        raise ValueError(f"range too long for one run: {start_day}..{end_day}")
    return start_day, end_day


# ---------- dbt ----------


def lake_bucket(environ: dict | None = None) -> str:
    """워크플로 환경 변수 LAKE_BUCKET (infra/terraform/main/pipeline_workflow.tf)."""
    environ = os.environ if environ is None else environ
    bucket = environ.get("LAKE_BUCKET")
    if not bucket:
        raise RuntimeError("LAKE_BUCKET environment variable is not set")
    return bucket


def work_root() -> str:
    for path in WRITABLE_CANDIDATES:
        if not path:
            continue
        try:
            probe = tempfile.mkdtemp(prefix="gh_archive_", dir=path)
            os.rmdir(probe)
            return path
        except OSError:
            continue
    raise RuntimeError(f"no writable directory in {WRITABLE_CANDIDATES}")


def dbt_vars(start_day: dt.date, end_day: dt.date) -> str:
    return json.dumps(
        {"start_day": start_day.isoformat(), "end_day": end_day.isoformat()}
    )


def dbt_command(project_dir: str, start_day: dt.date, end_day: dt.date) -> list[str]:
    return [
        sys.executable,
        "-c",
        DBT_ENTRY,
        "build",
        "--project-dir",
        project_dir,
        "--vars",
        dbt_vars(start_day, end_day),
    ]


def dbt_build(**context):
    start_day, end_day = run_days(context)
    started = time.time()
    root = os.path.join(work_root(), "gh_archive_work")
    project_dir = os.path.join(root, "dbt_project")
    # 코드 폴더는 읽기 전용일 수 있다. 쓸 수 있는 곳에 복사해서 돌린다.
    shutil.rmtree(root, ignore_errors=True)
    shutil.copytree(PROJECT_SRC, project_dir)

    env = os.environ.copy()
    env["PYTHONPATH"] = LIB_DIR + (
        os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else ""
    )
    env.update(
        {
            "LAKE_BUCKET": lake_bucket(),
            "DBT_PROFILES_DIR": project_dir,
            "DBT_TARGET_PATH": os.path.join(root, "target"),
            "DBT_LOG_PATH": os.path.join(root, "logs"),
            "DBT_SEND_ANONYMOUS_USAGE_STATS": "false",
            "DBT_PARTIAL_PARSE": "false",
            "TMPDIR": root,
        }
    )
    print(f"PIPELINE_DBT_START days={start_day}..{end_day}", flush=True)
    proc = subprocess.Popen(
        dbt_command(project_dir, start_day, end_day),
        env=env,
        cwd=project_dir,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    for line in proc.stdout:
        print(line, end="", flush=True)
    returncode = proc.wait()
    result = {
        "start_day": start_day.isoformat(),
        "end_day": end_day.isoformat(),
        "returncode": returncode,
        "seconds": round(time.time() - started, 1),
    }
    print("PIPELINE_DBT_RESULT " + json.dumps(result), flush=True)
    if returncode != 0:
        raise RuntimeError(f"dbt build failed: {result}")
    return result


# ---------- 테이블 정리 ----------


def maintenance_statements(table: str) -> list[str]:
    """VACUUM은 테이블 속성의 보관 기간(기본 5일)을 따른다. 7일로 맞추고 실행한다."""
    return [
        f"alter table {table} set tblproperties "
        f"('vacuum_max_snapshot_age_seconds'='{SNAPSHOT_RETENTION_SECONDS}')",
        f"vacuum {table}",
    ]


def run_athena(athena, sql: str, poll_seconds: float = 2.0, timeout: int = 900) -> dict:
    """쿼리 하나를 끝까지 기다린다. 결과 위치는 workgroup이 강제한다 (athena.tf)."""
    query_id = athena.start_query_execution(QueryString=sql, WorkGroup=WORKGROUP)[
        "QueryExecutionId"
    ]
    deadline = time.time() + timeout
    while True:
        execution = athena.get_query_execution(QueryExecutionId=query_id)[
            "QueryExecution"
        ]
        state = execution["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        if time.time() > deadline:
            athena.stop_query_execution(QueryExecutionId=query_id)
            raise TimeoutError(f"athena query timed out: {sql}")
        time.sleep(poll_seconds)
    if state != "SUCCEEDED":
        reason = execution["Status"].get("StateChangeReason", "")
        raise RuntimeError(f"athena {state}: {reason} :: {sql}")
    stats = execution.get("Statistics", {})
    return {
        "query_id": query_id,
        "seconds": round(stats.get("TotalExecutionTimeInMillis", 0) / 1000, 2),
        "scanned_bytes": stats.get("DataScannedInBytes", 0),
    }


def maintain_tables(**context):
    import boto3

    athena = boto3.client("athena", region_name=REGION)
    results = {}
    for table in INCREMENTAL_TABLES:
        for sql in maintenance_statements(table):
            step = sql.split()[0]
            results[f"{table}:{step}"] = run_athena(athena, sql)
            print(f"PIPELINE_MAINTAIN {table} {step} ok", flush=True)
    print("PIPELINE_MAINTAIN_RESULT " + json.dumps(results), flush=True)
    return results


# ---------- 인사이트 ----------


def generate_insights(**context):
    """build_bundle.py가 insights/insights_generator.py를 zip 루트에 넣는다."""
    import insights_generator

    return insights_generator.run(lake_bucket())


# ---------- Streamlit용 gold 내보내기 (ADR-026) ----------

GOLD_EXPORT_PREFIX = "exports/gold"
# Streamlit 화면이 쓰는 것만, 화면과 같은 범위로 (트렌딩·라벨 Top 20, 활동 최근 30일)
GOLD_EXPORTS = {
    "trending_repos": """
        select date_day, trending_rank, repo_name, rolling_7d_contributors,
               unique_contributors, rolling_7d_stars, rolling_7d_forks
        from gh_archive_gold.mart_trending_repos
        where trending_rank <= 20
        order by date_day desc, trending_rank, repo_name
    """,
    "activity_trends": """
        select date_day, event_category, event_count, wow_growth_rate
        from gh_archive_gold.mart_activity_trends
        where date_day > (select max(date_day) from gh_archive_gold.mart_activity_trends)
                         - interval '30' day
        order by date_day, event_count desc
    """,
    "label_usage": """
        select date_day, daily_rank, label_name, labeled_pr_count, unique_repos
        from gh_archive_gold.mart_label_usage
        where daily_rank <= 20
        order by date_day desc, daily_rank, label_name
    """,
}


# 문자열로 남길 칸. 나머지는 숫자 칸이다 (라벨 이름 "2024"가 숫자로 바뀌지 않게 칸으로 정한다).
TEXT_COLUMNS = {"date_day", "repo_name", "event_category", "label_name"}


def typed(value):
    """Athena 결과는 모두 문자열이다. 숫자 칸의 값을 int, 안 되면 float로 바꾼다."""
    if value is None:
        return None
    try:
        return int(value)
    except ValueError:
        return float(value)


def typed_rows(rows: list[dict]) -> list[dict]:
    return [
        {
            key: value if key in TEXT_COLUMNS else typed(value)
            for key, value in row.items()
        }
        for row in rows
    ]


def gold_manifest(tables: dict, now: dt.datetime | None = None) -> dict:
    now = now or dt.datetime.now(dt.UTC)
    days = [
        row["date_day"]
        for row in tables.get("trending_repos", [])
        if row.get("date_day")
    ]
    return {
        "exported_at": now.isoformat(timespec="seconds"),
        "data_date": max(days) if days else None,
        "rows": {name: len(rows) for name, rows in tables.items()},
    }


def export_gold(**context):
    import boto3
    import insights_generator

    athena = boto3.client("athena", region_name=REGION)
    s3 = boto3.client("s3", region_name=REGION)
    bucket = lake_bucket()
    tables = {
        name: typed_rows(insights_generator.query_rows(athena, sql))
        for name, sql in GOLD_EXPORTS.items()
    }
    manifest = gold_manifest(tables)
    # 데이터 파일을 먼저 쓰고 manifest를 마지막에 쓴다 (manifest가 있으면 데이터도 있다)
    for name, rows in {**tables, "manifest": manifest}.items():
        s3.put_object(
            Bucket=bucket,
            Key=f"{GOLD_EXPORT_PREFIX}/{name}.json",
            Body=json.dumps(rows, ensure_ascii=False).encode(),
            ContentType="application/json; charset=utf-8",
        )
    print("PIPELINE_EXPORT_RESULT " + json.dumps(manifest), flush=True)
    return manifest
