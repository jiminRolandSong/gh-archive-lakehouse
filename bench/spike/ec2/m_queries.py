"""스파이크: silver "너무 작음" 기준 ② 확인 (설계 §5, ADR-015 §5).

M 규모(07-20~26) silver에서 임시 Q1~Q3(sql/m_check/)를 DuckDB와 PostgreSQL로 실행해
엔진 간 시간 차이가 측정 오차 수준인지 본다. 정식 측정이 아니므로 bench/results/에 남기지 않는다.

- 콜드: OS 캐시 비우기 (+ PostgreSQL 재시작, DuckDB는 새 프로세스). bench/CACHES.md와 같은 방법
- 웜: 웜업 1회 뒤 같은 상태로 반복
- 두 엔진의 결과(요약값 한 행)가 같은지도 확인한다

사용법 (EC2, m_check.sh가 부른다):
    python m_queries.py --parquet ~/spike/m_0720/silver_events.parquet
"""

import argparse
import json
import os
import statistics
import subprocess
import sys

SQL_DIR = os.path.join(os.path.dirname(__file__), "..", "sql", "m_check")
QUERIES = ["q1_trending", "q2_retention", "q3_categories"]

# DuckDB는 매번 새 프로세스로 실행한다 (자체 버퍼가 남지 않게, CACHES.md).
DUCKDB_CHILD = """
import sys, time, duckdb
con = duckdb.connect()
con.sql("set enable_progress_bar = false")  # 진행 표시줄이 표준 출력에 섞이지 않게
con.sql("create view silver_events as select * from read_parquet('" + sys.argv[1] + "')")
sql = open(sys.argv[2]).read()
started = time.perf_counter()
row = con.sql(sql).fetchall()[0]
seconds = time.perf_counter() - started
print("SPIKE_RESULT", seconds, "|".join(str(v) for v in row))
"""


def drop_os_cache() -> None:
    subprocess.run(
        ["sudo", "sh", "-c", "sync; echo 3 > /proc/sys/vm/drop_caches"], check=True
    )


def restart_postgres() -> None:
    subprocess.run(["sudo", "systemctl", "restart", "postgresql"], check=True)


def run_duckdb(parquet: str, sql_path: str) -> tuple[float, str]:
    out = subprocess.run(
        [sys.executable, "-c", DUCKDB_CHILD, parquet, sql_path],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    # "SPIKE_RESULT <초> <결과 행>" 줄만 읽는다 (다른 출력이 섞여도 되게)
    _, seconds, row = next(
        line for line in out if line.startswith("SPIKE_RESULT ")
    ).split(" ", 2)
    return float(seconds), row


def run_postgres(sql_path: str) -> tuple[float, str]:
    with open(sql_path) as f:
        sql = f.read()
    out = subprocess.run(
        [
            "sudo",
            "-u",
            "postgres",
            "psql",
            "-qAt",
            "-v",
            "ON_ERROR_STOP=1",
            "-c",
            "\\timing on",
            "-c",
            sql,
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    # 출력: 결과 한 행, 그다음 "Time: 1234.567 ms (...)"
    row = next(line for line in out if not line.startswith("Time:"))
    ms = next(line for line in out if line.startswith("Time:")).split()[1]
    return float(ms) / 1000, row


def measure(engine: str, parquet: str, sql_path: str, repeats: int) -> dict:
    def once() -> tuple[float, str]:
        if engine == "duckdb":
            return run_duckdb(parquet, sql_path)
        return run_postgres(sql_path)

    cold, rows = [], set()
    for _ in range(repeats):
        if engine == "postgres":
            restart_postgres()
        drop_os_cache()
        seconds, row = once()
        cold.append(round(seconds, 3))
        rows.add(row)

    once()  # 웜업
    warm = []
    for _ in range(repeats):
        seconds, row = once()
        warm.append(round(seconds, 3))
        rows.add(row)

    return {
        "cold": cold,
        "cold_median": statistics.median(cold),
        "warm": warm,
        "warm_median": statistics.median(warm),
        "result": sorted(rows),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "--parquet", required=True, help="silver_events.parquet (M 규모)"
    )
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args()

    results = {}
    for query in QUERIES:
        sql_path = os.path.join(SQL_DIR, f"{query}.sql")
        results[query] = {
            engine: measure(engine, args.parquet, sql_path, args.repeats)
            for engine in ("duckdb", "postgres")
        }
        r = results[query]
        r["same_result"] = r["duckdb"]["result"] == r["postgres"]["result"]
        print(
            f"{query}: duckdb cold {r['duckdb']['cold_median']}s warm {r['duckdb']['warm_median']}s"
            f" | postgres cold {r['postgres']['cold_median']}s warm {r['postgres']['warm_median']}s"
            f" | same_result={r['same_result']}",
            flush=True,
        )

    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
