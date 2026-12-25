"""재현성 검사: 같은 설정으로 두 번 잰 결과의 중앙값이 임계값 안인지 (ADR-028 결정 2, 4단계).

두 회차의 결과 파일 목록(bench/ec2/run_round.sh가 data/rounds/<회차>.txt에 남김)을 받아
(실행 이름, 규모, 쿼리, 콜드/웜)마다 클라이언트 시간 중앙값을 비교한다.
- 통과: |중앙값1 − 중앙값2| ÷ 두 중앙값의 평균 ≤ 허용 편차, 또는 두 중앙값의 차이 ≤ 짧은 쿼리 예외
  - DuckDB·PostgreSQL(EC2 로컬): 5%, 0.05초 / Athena: 15%, 0.5초
- 시간과 별개로 행 수·결과 해시·스캔 바이트(있으면)는 두 회차가 똑같아야 한다.
- 실행 제한(10분)을 넘은 칸은 시간이 없다 (ADR-033 결정 8). 두 회차 모두 넘었으면 통과, 한 회차만 넘었으면 실패.
- 실패한 칸은 다시 돌려서 덮지 않는다. 판정을 repro_<시각>.jsonl로 남기고 원인을 조사한다.
- 실패가 하나라도 있으면 종료 코드 1.

사용법:
    python bench/check_repro.py data/rounds/r2.txt data/rounds/r3.txt --write bench/results   # 2차: r1은 예열 (ADR-033)
"""

import argparse
import json
import statistics
import subprocess
import sys
from collections import defaultdict
from datetime import UTC, datetime
from pathlib import Path

from check_consistency import is_measurement_row, run_label

REPO_ROOT = Path(__file__).resolve().parents[1]
# ADR-028 결정 2: 엔진 → (허용 편차, 짧은 쿼리 예외 초)
THRESHOLDS = {"duckdb": (0.05, 0.05), "postgres": (0.05, 0.05), "athena": (0.15, 0.5)}


# ---------- 계산 (파일 없이 테스트한다) ----------


def summarize_round(rows: list[dict]) -> dict:
    """한 회차의 결과 행 → (실행 이름, 규모, 쿼리, 모드)별 중앙값과 답."""
    groups = defaultdict(list)
    for row in rows:
        groups[
            (run_label(row), row["scale"].upper(), row["query"], row["mode"])
        ].append(row)
    summary = {}
    for key, picked in groups.items():
        # 앞선 반복이 끝났더라도 한 번이라도 제한을 넘으면 그 칸은 "10분 초과"다 (ADR-033 결정 8)
        if any(r.get("timed_out") for r in picked):
            summary[key] = {"engine": picked[0]["engine"], "over_limit": True}
            continue
        summary[key] = {
            "engine": picked[0]["engine"],
            "median": statistics.median(r["client_seconds"] for r in picked),
            "answers": sorted({(r["result_rows"], r["result_hash"]) for r in picked}),
            "bytes_scanned": sorted(
                {r["bytes_scanned"] for r in picked if "bytes_scanned" in r}
            ),
        }
    return summary


def compare(first: dict, second: dict) -> dict:
    """두 회차의 같은 칸 하나를 비교한다."""
    over_limit = [bool(first.get("over_limit")), bool(second.get("over_limit"))]
    if any(over_limit):
        problems = [] if all(over_limit) else ["한 회차만 실행 제한 초과"]
        return {"over_limit": over_limit, "passed": not problems, "problems": problems}
    tolerance, floor = THRESHOLDS[first["engine"]]
    m1, m2 = first["median"], second["median"]
    diff = abs(m1 - m2)
    mean = (m1 + m2) / 2
    relative = diff / mean if mean else 0.0
    problems = []
    if relative > tolerance and diff > floor:
        problems.append(f"중앙값 차이 {relative:.1%} ({diff:.3f}초) > {tolerance:.0%}")
    if first["answers"] != second["answers"] or len(first["answers"]) != 1:
        problems.append("결과(행 수·해시)가 다름")
    if first["bytes_scanned"] != second["bytes_scanned"]:
        problems.append("스캔 바이트가 다름")
    return {
        "median_1": m1,
        "median_2": m2,
        "relative_diff": round(relative, 4),
        "abs_diff_seconds": round(diff, 3),
        "tolerance": tolerance,
        "floor_seconds": floor,
        "passed": not problems,
        "problems": problems,
    }


# ---------- 파일 ----------


def read_round(list_file: Path) -> list[dict]:
    """회차 목록 파일(결과 파일 경로 한 줄씩) → 측정 결과 행과 제한 초과 행. 적재 기록·판정 파일은 건너뛴다."""
    rows = []
    for name in list_file.read_text(encoding="utf-8").split():
        for line in (REPO_ROOT / name).read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if is_measurement_row(row) or row.get("timed_out"):
                rows.append(row)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("round1", type=Path)
    parser.add_argument("round2", type=Path)
    parser.add_argument(
        "--write", type=Path, help="판정 파일을 쓸 폴더 (없으면 출력만)"
    )
    args = parser.parse_args()

    first = summarize_round(read_round(args.round1))
    second = summarize_round(read_round(args.round2))
    checked_at = datetime.now(UTC)
    git_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.strip()
    records = []
    for key in sorted(set(first) | set(second)):
        label, scale, query, mode = key
        if key not in first or key not in second:
            result = {"passed": False, "problems": ["한 회차에만 있음"]}
        else:
            result = compare(first[key], second[key])
        status = "통과" if result["passed"] else "실패"
        detail = (
            f"{result['median_1']:.3f}s / {result['median_2']:.3f}s ({result['relative_diff']:.1%})"
            if "median_1" in result
            else "실행 제한 초과"
            if any(result.get("over_limit", []))
            else ""
        )
        print(
            f"{status} {label:28} {scale:2} {query:26} {mode:4} {detail} {'; '.join(result['problems'])}"
        )
        records.append(
            {
                "checked_at": checked_at.isoformat(),
                "git_sha": git_sha,
                "rounds": [args.round1.name, args.round2.name],
                "run": label,
                "scale": scale,
                "query": query,
                "mode": mode,
                **result,
            }
        )

    failed = [r for r in records if not r["passed"]]
    print(f"\n{len(records)}칸 중 실패 {len(failed)}칸")
    if args.write:
        args.write.mkdir(parents=True, exist_ok=True)
        out = args.write / f"repro_{checked_at.strftime('%Y%m%dT%H%M%SZ')}.jsonl"
        with out.open("x", encoding="utf-8") as f:  # 새 파일만 만든다 (CLAUDE.md §5-2)
            for record in records:
                f.write(json.dumps(record, ensure_ascii=False) + "\n")
        print(f"판정 기록: {out}")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
