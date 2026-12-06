"""방향 확정 판정 (ADR-032): 불안정 칸이라도 모든 회차에서 같은 방향으로 크게 다르면 "어느 쪽이 빠른가"만 결론으로 쓴다.

규칙:
- 회차마다 같은 칸의 비율(변형/기준, 엔진 비교는 두 번째로 빠른 엔진/가장 빠른 엔진)을 따로 계산한다.
- 모든 회차에서 비율이 DIRECTION_RATIO 이상(느림) 또는 1/DIRECTION_RATIO 이하(빠름)로 같은 쪽이면 방향 확정.
- 크기("몇 배")는 결론으로 쓰지 않는다. 표에는 회차별 비율 범위를 함께 적는다.

회차 목록 파일(예: bench/results/ec2_session_20261206/r1.txt)은 한 줄에 결과 파일 경로 하나다.
"""

from pathlib import Path

from engine_calc import engine_rows, latest_engine_runs, main_table
from layout_calc import experiment_rows, latest_runs, measurement_rows, read_jsonl

# 30% 이상 차이. 2026-12-06 세션에서 본 회차 사이 흔들림(최대 약 13%)의 두 배를 넘는 크기 (ADR-032)
DIRECTION_RATIO = 1.3


def read_round(list_file: Path, repo_root: Path) -> list[dict]:
    """회차 목록 파일 하나 → 그 회차 결과 파일들의 행."""
    paths = [
        repo_root / line.strip()
        for line in list_file.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    return read_jsonl(paths)


def side(ratio: float) -> str | None:
    """비율 하나가 어느 쪽으로 충분히 큰가. 임계값 안이면 None."""
    if ratio >= DIRECTION_RATIO:
        return "느림"
    if ratio <= 1 / DIRECTION_RATIO:
        return "빠름"
    return None


def confirmed(ratios: list[float]) -> str | None:
    """모든 회차 비율이 같은 쪽으로 충분히 크면 그 쪽("빠름"·"느림"), 아니면 None."""
    sides = {side(r) for r in ratios}
    if len(sides) == 1 and None not in sides:
        return sides.pop()
    return None


def layout_key(line: dict) -> tuple:
    """5단계 표 한 줄을 회차와 상관없이 가리키는 키."""
    return (
        line["experiment"],
        line["engine"],
        line["scale"],
        line["mode"],
        line["base"]["layout"],
        line["base"]["query"],
        line["variant"]["layout"],
        line["variant"]["query"],
    )


def layout_directions(rounds: list[list[dict]]) -> dict:
    """5단계: 키 → {"direction", "ratios"}. 모든 회차에 있는 칸만."""
    ratios = {}
    for round_rows in rounds:
        runs = latest_runs(measurement_rows(round_rows, since=None))
        for line in experiment_rows(runs, set(), set()):
            ratios.setdefault(layout_key(line), []).append(line["ratio"])
    return {
        key: {"direction": confirmed(values), "ratios": values}
        for key, values in ratios.items()
        if len(values) == len(rounds)
    }


def fastest_gap(line: dict) -> tuple[str, float] | None:
    """엔진 비교 한 줄 → (가장 빠른 실행, 두 번째로 빠른 실행/가장 빠른 실행). 칸이 하나면 None."""
    medians = sorted((c["median"], name) for name, c in line["cells"].items())
    if len(medians) < 2:
        return None
    return medians[0][1], medians[1][0] / medians[0][0]


def engine_directions(rounds: list[list[dict]]) -> dict:
    """6단계: (규모, 쿼리, 모드) → {"fastest", "ratios"}. 모든 회차에서 같은 실행이 DIRECTION_RATIO 이상 앞설 때만 fastest가 있다."""
    gaps = {}
    for round_rows in rounds:
        runs = latest_engine_runs(engine_rows(round_rows, since=None))
        for line in main_table(runs, set(), set()):
            gap = fastest_gap(line)
            if gap:
                gaps.setdefault(
                    (line["scale"], line["query"], line["mode"]), []
                ).append(gap)
    result = {}
    for key, values in gaps.items():
        if len(values) != len(rounds):
            continue
        names = {name for name, _ in values}
        ratios = [ratio for _, ratio in values]
        clear = len(names) == 1 and all(r >= DIRECTION_RATIO for r in ratios)
        result[key] = {"fastest": names.pop() if clear else None, "ratios": ratios}
    return result


def ratio_range(ratios: list[float]) -> str:
    return f"{min(ratios):.2f}~{max(ratios):.2f}×"


def add_layout_marks(lines: list[dict], directions: dict) -> None:
    """불안정 칸 중 방향이 확정된 줄에 "방향 확정 (회차별 비율 범위)" 표시를 더한다."""
    for line in lines:
        found = directions.get(layout_key(line))
        if "불안정" not in line["marks"] or not found or not found["direction"]:
            continue
        if found["direction"] == "빠름" and line["verdict"] != "변형이 빠름":
            continue
        if found["direction"] == "느림" and line["verdict"] != "변형이 느림":
            continue
        line["marks"].append(f"방향 확정 {ratio_range(found['ratios'])}")


def add_engine_marks(lines: list[dict], directions: dict) -> None:
    """가장 빠른 실행이 모든 회차에서 같고 충분히 앞서면 line["fastest_note"]에 회차별 격차 범위를 적는다."""
    for line in lines:
        found = directions.get((line["scale"], line["query"], line["mode"]))
        if found and found["fastest"] == line["fastest"]:
            line["fastest_note"] = f"방향 확정 {ratio_range(found['ratios'])}"
