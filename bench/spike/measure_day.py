"""GH Archive 원본(json.gz)으로 크기표를 만든다: 행 수, 이벤트 타입 분포, bronze·silver Parquet 크기.

1단계 스파이크용. silver 칸 정의는 설계 문서 §4와 같다.
bronze = 공통 칸 + payload(JSON 문자열), silver_events = 7칸,
silver_pr_labels = labeled 이벤트의 payload.labels를 펼친 것 (ADR-016).

사용법:
    python bench/spike/measure_day.py data/raw/2026-07-22-*.json.gz --out /tmp/measure
"""

import argparse
import glob
import json
import os
import time

import duckdb

SQL_DIR = os.path.join(os.path.dirname(__file__), "sql")


def read_sql(name: str, source: str) -> str:
    """sql/ 폴더의 쿼리를 읽어 원본 파일 목록 자리를 채운다."""
    with open(os.path.join(SQL_DIR, name)) as f:
        return f.read().replace("{source}", source)


def copy_to_parquet(con, name: str, source: str, out_dir: str) -> dict:
    """쿼리 결과를 zstd Parquet 한 파일로 쓰고, 행 수·크기·걸린 시간을 돌려준다."""
    path = os.path.join(out_dir, f"{name}.parquet")
    started = time.time()
    query = read_sql(f"{name}.sql", source)
    con.sql(f"copy ({query}) to '{path}' (format parquet, compression zstd)")
    rows = con.sql(f"select count(*) from '{path}'").fetchall()[0][0]
    return {
        "rows": rows,
        "parquet_mb": round(os.path.getsize(path) / 1e6, 2),
        "seconds": round(time.time() - started, 1),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("files", nargs="+", help="json.gz 파일 (glob 가능)")
    parser.add_argument("--out", required=True, help="Parquet 출력 디렉터리")
    parser.add_argument("--memory-limit", default="2GB")
    args = parser.parse_args()

    files = sorted(path for pattern in args.files for path in glob.glob(pattern))
    os.makedirs(args.out, exist_ok=True)
    source = "[" + ", ".join(f"'{path}'" for path in files) + "]"

    con = duckdb.connect()
    con.sql(f"set memory_limit = '{args.memory_limit}'")
    con.sql(f"set temp_directory = '{os.path.join(args.out, 'tmp')}'")

    result = {
        "files": len(files),
        "gz_mb": round(sum(os.path.getsize(path) for path in files) / 1e6, 2),
    }
    for name in ("bronze_events", "silver_events", "silver_pr_labels"):
        result[name] = copy_to_parquet(con, name, source, args.out)

    silver = os.path.join(args.out, "silver_events.parquet")
    result["event_types"] = dict(
        con.sql(
            f"select event_type, count(*) from '{silver}' group by 1 order by 2 desc"
        ).fetchall()
    )
    result["distinct_event_id"] = con.sql(
        f"select count(distinct event_id) from '{silver}'"
    ).fetchall()[0][0]
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
