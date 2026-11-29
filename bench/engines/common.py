"""엔진 실행기가 함께 쓰는 계산과 기록 함수 (4단계, CLAUDE.md §5).

엔진과 상관없는 일만 둔다: 결과 해시, 쿼리 순서 섞기, 중앙값 요약, git 정보, 결과 파일에 추가.
엔진마다 다른 일(접속, 콜드 상태 만들기, 시간·스캔량 읽기)은 각 실행기 파일에 둔다.
3단계 Snowflake 기준값 실행기(snowflake_native.py)에서 옮겨 왔다. 동작은 같다.
"""

import hashlib
import json
import random
import statistics
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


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


def round_orders(names: list[str], rounds: int, rng: random.Random) -> list[list[str]]:
    """라운드마다 쿼리 순서를 섞는다 (CLAUDE.md §5-6)."""
    orders = []
    for _ in range(rounds):
        order = list(names)
        rng.shuffle(order)
        orders.append(order)
    return orders


def summarize(values: list[float]) -> dict:
    """대표값은 중앙값, 최소·최대도 함께 (CLAUDE.md §5-5)."""
    return {
        "median": statistics.median(values),
        "min": min(values),
        "max": max(values),
    }


def git_info() -> dict:
    """결과 행에 남길 git SHA와, 커밋하지 않은 변경이 있었는지 (CLAUDE.md §5-3)."""
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.strip()
    dirty = subprocess.run(
        ["git", "status", "--porcelain"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.strip()
    return {"git_sha": sha, "git_dirty": bool(dirty)}


def append_result(path: Path, row: dict) -> None:
    # 추가만 한다 (CLAUDE.md §5-2). 중간에 멈춰도 그때까지의 결과가 남는다.
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False, default=str) + "\n")
