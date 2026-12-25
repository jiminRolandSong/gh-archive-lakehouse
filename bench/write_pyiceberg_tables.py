"""2차 변형 테이블을 DuckDB로 읽고 PyIceberg로 쓴다 (ADR-013 E3, ADR-033 결정 4).

- silver_day_rg24: silver_day와 같은 행·같은 순서, 하루 파일 1개 안에 행 그룹 약 24개 (E2 행 그룹 통제)
- silver_day_sorted: 하루 안에서 repo_id로 정렬, 나머지 설정은 silver_day_rg24와 같다 (E3)
두 테이블의 차이는 행 순서뿐이다. Athena로는 행 그룹 크기도 파일 단위 정렬도 정할 수 없어서 따로 만든다.

순서: silver_day 로컬 사본(fetch_tables.py)의 하루 파일을 하나씩 읽는다 → 하루 = append 한 번 = 파일 1개.
모든 날을 다 쓴 뒤 테이블을 한 번에 만든다. 중간에 실패하면 Glue에 테이블이 생기지 않는다
(S3에 남은 파일은 지우고 다시 한다. 위치가 비어 있지 않으면 시작하지 않는다).
끝나면 행 수, 파일 수, 행 그룹 수가 기대와 같은지 확인하고 다르면 종료 코드 1로 멈춘다.

S3·Glue에 쓰는 실행이라 --allow-cloud 없이는 실행되지 않는다 (CLAUDE.md §6). 사람이 실행한다.

사용법:
    pip install -r requirements-write.txt
    python bench/fetch_tables.py --layout silver_day --scale s
    python bench/write_pyiceberg_tables.py --layouts silver_day_rg24 silver_day_sorted --scale s --allow-cloud
"""

import argparse
import json
import math
from pathlib import Path

from fetch_tables import split_s3_uri
from inspect_files import current_snapshot_summary, snapshot_problems

REPO_ROOT = Path(__file__).resolve().parents[1]
DATA_DIR = REPO_ROOT / "data" / "bench"
LAYOUTS_DIR = REPO_ROOT / "bench" / "layouts"
REGION = "us-east-1"
TABLE = "silver_events"
PYICEBERG_LAYOUTS = ["silver_day_rg24", "silver_day_sorted"]
# 하루 388만~406만 행(7월 20~26일 실측) → 하루 행 그룹 23~24개
ROW_GROUP_ROWS = 169_500
TABLE_PROPERTIES = {
    "write.parquet.row-group-limit": str(ROW_GROUP_ROWS),
    "write.parquet.compression-codec": "zstd",
    # PyIceberg는 압축 전 메모리 크기로 파일을 나눈다 (기본 512MB). 하루가 파일 2개로 갈라지지 않게 크게 둔다
    "write.target-file-size-bytes": str(8 * 1024**3),
}


# ---------- 계산 (AWS 없이 테스트한다) ----------


def expected_row_groups(row_count: int) -> int:
    return math.ceil(row_count / ROW_GROUP_ROWS)


def target_location(source_location: str, layout: str, scale: str) -> str:
    """silver_day 테이블 위치에서 같은 버킷의 변형 테이블 위치를 만든다."""
    bucket, _ = split_s3_uri(source_location)
    return f"s3://{bucket}/bench/{layout}_{scale}/{TABLE}"


def table_problems(files: list[dict], day_rows: list[int]) -> list[str]:
    """만든 테이블의 파일 목록이 기대와 다른 점. files = [{"record_count", "row_groups"}], day_rows = 원본의 날별 행 수."""
    if len(files) != len(day_rows):
        return [f"파일 {len(files)}개, 기대 {len(day_rows)}개 (하루 1개)"]
    problems = []
    written = sorted(f["record_count"] for f in files)
    if written != sorted(day_rows):
        problems.append(f"날별 행 수가 다르다: {written} vs {sorted(day_rows)}")
    for f in files:
        expected = expected_row_groups(f["record_count"])
        if f["row_groups"] != expected:
            problems.append(f"행 그룹 {f['row_groups']}개, 기대 {expected}개")
    return problems


# ---------- 원본 사본 ----------


def source_day_files(con, table_dir: Path) -> list[dict]:
    """silver_day 사본의 하루 파일과 행 수. 현재 스냅샷과 다르면 멈춘다."""
    fetched = json.loads((table_dir / "_fetched.json").read_text(encoding="utf-8"))
    metadata_path = table_dir / "metadata" / fetched["metadata_file"]
    summary = current_snapshot_summary(
        json.loads(metadata_path.read_text(encoding="utf-8"))
    )
    count_sql = (REPO_ROOT / "bench" / "inspect" / "file_info.sql").read_text(
        encoding="utf-8"
    )
    files = []
    for path in sorted((table_dir / "data").rglob("*.parquet")):
        _, row_count, _ = con.execute(count_sql, [path.as_posix()]).fetchone()
        files.append(
            {
                "path": path,
                "record_count": row_count,
                "file_bytes": path.stat().st_size,
            }
        )
    problems = snapshot_problems(summary, files)
    if problems:
        raise SystemExit(f"{table_dir}가 현재 스냅샷과 다르다: {'; '.join(problems)}")
    return files


# ---------- 쓰기 ----------


def write_table(con, catalog, source, identifier, location, sql, days) -> None:
    """하루 파일마다 append 한 번. 마지막에 테이블 생성까지 한 번에 커밋한다."""
    with catalog.create_table_transaction(
        identifier,
        schema=source.schema(),
        location=location,
        partition_spec=source.spec(),
        properties=TABLE_PROPERTIES,
    ) as transaction:
        for day in days:
            rows = con.execute(sql, [day["path"].as_posix()]).to_arrow_table()
            transaction.append(rows)
            print(f"  {day['path'].parent.name}: {rows.num_rows:,}행")


def written_files(table) -> list[dict]:
    """현재 스냅샷의 데이터 파일. split_offsets에는 행 그룹마다 시작 위치가 하나씩 있다."""
    return [
        {
            "record_count": f["record_count"],
            "row_groups": len(f["split_offsets"]),
            "file_bytes": f["file_size_in_bytes"],
        }
        for f in table.inspect.files().to_pylist()
    ]


def location_is_empty(s3, location: str) -> bool:
    bucket, prefix = split_s3_uri(location + "/")
    return (
        s3.list_objects_v2(Bucket=bucket, Prefix=prefix, MaxKeys=1).get("KeyCount") == 0
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--layouts", nargs="+", required=True, choices=PYICEBERG_LAYOUTS
    )
    parser.add_argument("--scale", required=True, choices=["xs", "s", "m"])
    parser.add_argument(
        "--allow-cloud",
        action="store_true",
        help="S3·Glue에 쓰는 실행임을 확인한다 (CLAUDE.md §6)",
    )
    args = parser.parse_args()
    if not args.allow_cloud:
        parser.error("S3와 Glue에 테이블을 만든다. --allow-cloud를 붙여 실행한다.")

    import boto3
    import duckdb
    from pyiceberg.catalog import load_catalog

    source_dir = DATA_DIR / f"silver_day_{args.scale}" / TABLE
    if not (source_dir / "_fetched.json").exists():
        raise SystemExit(
            f"{source_dir}가 없다. 먼저: python bench/fetch_tables.py --layout silver_day --scale {args.scale}"
        )
    con = duckdb.connect()
    days = source_day_files(con, source_dir)
    s3 = boto3.client("s3", region_name=REGION)
    catalog = load_catalog(
        "glue", **{"type": "glue", "glue.region": REGION, "s3.region": REGION}
    )
    source = catalog.load_table(f"gh_archive_bench_silver_day_{args.scale}.{TABLE}")

    for layout in args.layouts:
        identifier = f"gh_archive_bench_{layout}_{args.scale}.{TABLE}"
        location = target_location(source.location(), layout, args.scale)
        print(f"\n===== {identifier} =====")
        if catalog.table_exists(identifier):
            raise SystemExit("이미 있다. 고정 테이블은 다시 만들지 않는다 (ADR-029).")
        if not location_is_empty(s3, location):
            raise SystemExit(
                f"bench/{layout}_{args.scale}/에 파일이 남아 있다. 확인하고 비운 뒤 다시 한다."
            )
        sql = (LAYOUTS_DIR / layout / "select_day.sql").read_text(encoding="utf-8")
        write_table(con, catalog, source, identifier, location, sql, days)

        table = catalog.load_table(identifier)
        files = written_files(table)
        problems = table_problems(files, [d["record_count"] for d in days])
        if problems:
            raise SystemExit("만든 테이블이 기대와 다르다: " + "; ".join(problems))
        print(
            f"완료: {sum(f['record_count'] for f in files):,}행, 파일 {len(files)}개, "
            f"행 그룹 {[f['row_groups'] for f in files]}, "
            f"{sum(f['file_bytes'] for f in files):,} 바이트, "
            f"스냅샷 {table.current_snapshot().snapshot_id}"
        )


if __name__ == "__main__":
    main()
