"""엔진 간 결과 정합성 검사 (CLAUDE.md §5-7, 4단계).

결과 파일(*.jsonl)을 읽어 같은 규모·같은 쿼리의 측정끼리 결과(행 수 + 정렬 후 해시)를 비교한다.
- 실행(run) 하나 = 결과 파일 하나. 엔진·레이아웃·PG 레이아웃이 달라도 같은 데이터이므로 답이 같아야 한다.
  Snowflake 기준값(snowflake_native, M, Q1~Q4)도 같은 기준으로 함께 비교한다.
- 상태: match(모두 같음) / mismatch(실행끼리 다름) / unstable(한 실행 안에서 반복마다 다름) /
  single(비교할 다른 실행이 없음).
- mismatch·unstable이면 그 규모·쿼리의 측정은 무효다. 결과 파일은 고치지 않으므로(§5-2) 판정을
  별도 파일 consistency_<시각>.jsonl에 남기고, 리포트가 이 파일을 보고 무효를 표시한다.
- mismatch·unstable이 하나라도 있으면 종료 코드 1 (측정 절차를 멈추게 한다).

사용법:
    python bench/check_consistency.py data/bench_dev_results                 # 개발 결과 확인만
    python bench/check_consistency.py bench/results --write bench/results    # 정식 결과 판정 기록
"""

import argparse
import json
import subprocess
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]


# ---------- 계산 (파일 없이 테스트한다) ----------


def run_label(row: dict) -> str:
    """사람이 읽는 실행 이름: 엔진/레이아웃[/PG 레이아웃][/s3]."""
    parts = [row["engine"]]
    if row.get("layout_id") and row["layout_id"] != row["engine"]:
        parts.append(row["layout_id"])
    if row.get("pg_layout"):
        parts.append(row["pg_layout"])
    if (
        row.get("data_location_id") == "s3"
    ):  # DuckDB S3 직접 읽기 (ADR-011)는 다른 실행으로 센다
        parts.append("s3")
    return "/".join(parts)


def group_runs(rows: list[dict]) -> dict:
    """(규모, 쿼리) → 실행(파일)별 서로 다른 (행 수, 해시) 집합."""
    groups = defaultdict(lambda: defaultdict(set))
    for row in rows:
        key = (row["scale"].upper(), row["query"])
        run = (run_label(row), row["run_id"], row["_file"])
        groups[key][run].add((row["result_rows"], row["result_hash"]))
    return groups


def verdict(runs: dict) -> str:
    """실행별 결과 집합 → 상태."""
    if any(len(results) > 1 for results in runs.values()):
        return "unstable"
    if len(runs) < 2:
        return "single"
    distinct = {next(iter(results)) for results in runs.values()}
    return "match" if len(distinct) == 1 else "mismatch"


# ---------- 파일 ----------


def is_measurement_row(row: dict) -> bool:
    """시간 측정 결과 행인가: 엔진·쿼리·시간·결과 해시가 모두 있다.

    적재 기록·판정 파일·파일 구조 기록(files_*)은 결과 해시가 없고, DuckDB 프로파일 기록(explain_duckdb_*)은
    결과 해시·쿼리는 있지만 엔진·시간 칸이 없다 (2026-12-06 EC2에서 이 행 때문에 멈췄다).
    """
    return all(
        key in row for key in ("engine", "query", "client_seconds", "result_hash")
    )


def read_result_rows(paths: list[Path]) -> list[dict]:
    """측정 결과 행만 읽는다 (is_measurement_row)."""
    files = []
    for path in paths:
        files.extend(sorted(path.glob("*.jsonl")) if path.is_dir() else [path])
    rows = []
    for file in files:
        for line in file.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if is_measurement_row(row):
                rows.append({**row, "_file": file.name})
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("paths", nargs="+", type=Path, help="결과 파일 또는 폴더")
    parser.add_argument(
        "--write", type=Path, help="판정 파일을 쓸 폴더 (없으면 출력만)"
    )
    args = parser.parse_args()

    groups = group_runs(read_result_rows(args.paths))
    checked_at = datetime.now(UTC)
    git_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.strip()
    records = []
    for (scale, query), runs in sorted(groups.items()):
        status = verdict(runs)
        print(
            f"{scale:2} {query:26} {status:9} "
            + ", ".join(sorted({r[0] for r in runs}))
        )
        if status in ("mismatch", "unstable"):
            for (label, run_id, file), results in sorted(runs.items()):
                for rows, digest in sorted(results):
                    print(
                        f"     {label:28} {run_id} rows {rows:>6} hash {digest[:12]}  ({file})"
                    )
        records.append(
            {
                "checked_at": checked_at.isoformat(),
                "git_sha": git_sha,
                "scale": scale,
                "query": query,
                "status": status,
                "runs": [
                    {
                        "run": label,
                        "run_id": run_id,
                        "file": file,
                        "results": sorted(results),
                    }
                    for (label, run_id, file), results in sorted(runs.items())
                ],
            }
        )

    bad = [r for r in records if r["status"] in ("mismatch", "unstable")]
    print(f"\n{len(records)}개 (규모, 쿼리) 중 무효 {len(bad)}개")
    if args.write:
        args.write.mkdir(parents=True, exist_ok=True)
        out = args.write / f"consistency_{checked_at.strftime('%Y%m%dT%H%M%SZ')}.jsonl"
        with out.open("x", encoding="utf-8") as f:  # 새 파일만 만든다 (§5-2)
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"판정 기록: {out}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
