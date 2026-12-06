"""E2 변형 테이블 silver_hourly를 1시간 구간씩 INSERT로 채운다 (5단계, ADR-031 결정 1).

bench/layouts/silver_hourly/<규모>.sql 1/4로 만든 빈 테이블에, 고정 테이블 silver_day_<규모>에서
1시간 구간 하나씩 넣는다 (XS 1번, S 24번, M 168번). 매시 들어온 데이터를 컴팩션하기 전의 모양이다.

- SQL은 bench/layouts/silver_hourly/insert_<규모>.sql 하나이고, 구간은 Athena 실행 파라미터로 넘긴다
  (문자열 조합 금지, CLAUDE.md §4).
- Athena 비용이 드는 실행이라 --allow-cloud 없이는 실행되지 않는다 (CLAUDE.md §6). 사람이 실행한다.
- 이미 행이 있는 테이블에는 넣지 않는다 (두 번 실행하면 행이 두 배가 된다).
  중간에 실패하면 테이블을 지우고 S3 위치를 비운 뒤 1/4부터 다시 한다 (README.md).

사용법 (비용 발생, 사람이 실행):
    python bench/insert_hourly.py --scale s --allow-cloud
"""

import argparse
import json
import time
import tomllib
from pathlib import Path
from urllib.parse import urlparse

REPO_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = REPO_ROOT / "bench" / "config" / "athena.toml"
LAYOUT_DIR = REPO_ROOT / "bench" / "layouts" / "silver_hourly"
# 규모별 1시간 구간 수 (ADR-016: XS = 07-22 14시, S = 07-22, M = 07-20~26)
HOURS = {"xs": 1, "s": 24, "m": 168}
POLL_SECONDS = 1.0


# ---------- 계산 (AWS 없이 테스트한다) ----------


def hour_parameters(hour: int) -> list[str]:
    """구간 하나의 실행 파라미터. insert_<규모>.sql의 ? 두 개 = 시작·끝 시간 수."""
    return [str(hour), str(hour + 1)]


def table_is_empty(metadata: dict) -> bool:
    """Iceberg 메타데이터에 현재 스냅샷이 없으면 빈 테이블이다 (데이터를 넣은 적이 없다)."""
    snapshot_id = metadata.get("current-snapshot-id")
    return snapshot_id is None or snapshot_id == -1


# ---------- AWS ----------


def current_metadata(glue, s3, database: str, table: str) -> dict:
    """Glue가 가리키는 현재 메타데이터 파일을 읽는다."""
    parameters = glue.get_table(DatabaseName=database, Name=table)["Table"][
        "Parameters"
    ]
    location = urlparse(parameters["metadata_location"])
    body = s3.get_object(Bucket=location.netloc, Key=location.path.lstrip("/"))["Body"]
    return json.loads(body.read())


def run_insert(athena, workgroup: str, sql: str, parameters: list[str]) -> dict:
    """INSERT 하나를 실행하고 끝날 때까지 기다린다. 실패하면 멈춘다."""
    query_id = athena.start_query_execution(
        QueryString=sql,
        ExecutionParameters=parameters,
        WorkGroup=workgroup,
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
        time.sleep(POLL_SECONDS)
    stats = execution["Statistics"]
    return {
        "query_id": query_id,
        "seconds": stats.get("TotalExecutionTimeInMillis", 0) / 1000,
        "bytes_scanned": stats.get("DataScannedInBytes", 0),
    }


def insert_all(athena, workgroup: str, scale: str) -> int:
    """빈 silver_hourly_<규모>에 1시간 구간을 모두 넣고 스캔 바이트 합계를 돌려준다.

    bench/make_layout_tables.py도 이 함수를 쓴다. 빈 테이블인지는 부르는 쪽이 먼저 확인한다.
    """
    sql = (LAYOUT_DIR / f"insert_{scale}.sql").read_text(encoding="utf-8")
    hours = HOURS[scale]
    total_bytes = 0
    for hour in range(hours):
        try:
            run = run_insert(athena, workgroup, sql, hour_parameters(hour))
        except RuntimeError as error:
            raise SystemExit(
                f"{hour}번째 구간에서 실패: {error}\n"
                "테이블을 지우고 S3 위치를 비운 뒤 1/4부터 다시 한다 (README.md)."
            ) from error
        total_bytes += run["bytes_scanned"]
        print(
            f"{hour + 1}/{hours} 구간 +{hour}h: {run['seconds']:.1f}초, "
            f"스캔 {run['bytes_scanned'] / 1024**2:.1f}MB ({run['query_id']})"
        )
    return total_bytes


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--scale", required=True, choices=sorted(HOURS))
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
    athena = boto3.client("athena", region_name=config["region"])
    glue = boto3.client("glue", region_name=config["region"])
    s3 = boto3.client("s3", region_name=config["region"])
    database = f"gh_archive_bench_silver_hourly_{args.scale}"

    metadata = current_metadata(glue, s3, database, "silver_events")
    if not table_is_empty(metadata):
        raise SystemExit(
            f"{database}.silver_events에 이미 데이터가 있다. 두 번 넣지 않는다 (README.md)."
        )

    total_bytes = insert_all(athena, config["workgroup"], args.scale)
    cost = total_bytes / 1024**4 * config["price_per_tb_usd"]
    print(
        f"완료: INSERT {HOURS[args.scale]}번, 스캔 합계 {total_bytes / 1024**3:.2f}GB "
        f"(약 ${cost:.3f}, 쿼리당 최소 10MB 과금은 빼고 계산)"
    )
    print(f"다음: bench/layouts/silver_hourly/{args.scale}.sql의 2/4~4/4를 실행한다.")


if __name__ == "__main__":
    main()
