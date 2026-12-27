"""2차 측정 결과 → 대시보드 Benchmark 탭이 읽는 JSON (ADR-035, CLAUDE.md §5-8: 수치를 손으로 옮기지 않는다).

bench/results/의 결과 파일만 읽어 bench/report/output/second_round/dashboard.json을 쓴다.
계산과 판정은 5·6단계 리포트와 같은 함수를 쓴다. 그래서 숫자가 phase5_layout.md·phase6_engines.md와 같다.
시각이나 git SHA를 넣지 않아서 결과 파일이 같으면 언제 만들어도 내용이 같다 (테스트가 확인).

사용법:
    python bench/report/dashboard_data.py
"""

import json
from pathlib import Path

from direction import (
    add_layout_marks,
    engine_directions,
    layout_directions,
    layout_key,
    read_round,
)
from engine_calc import engine_rows, latest_engine_runs, main_table
from layout_calc import (
    experiment_rows,
    invalid_marks,
    latest_runs,
    measurement_rows,
    read_jsonl,
    unstable_marks,
    verdicts_between,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = REPO_ROOT / "bench" / "results"
OUTPUT_FILE = (
    REPO_ROOT / "bench" / "report" / "output" / "second_round" / "dashboard.json"
)
# 2차 세션 (ADR-033). 1회차는 예열이라 방향 판정에 넣지 않는다
SESSION_DIR = RESULTS_DIR / "ec2_session_20261225"
SINCE = "20261225T140343Z"
ROUND_FILES = [SESSION_DIR / "r2.txt", SESSION_DIR / "r3.txt"]

# 앱은 영어라 리포트의 한국어 판정을 짧은 영어 값으로 바꾼다
VERDICTS = {
    "차이 없음": "no difference",
    "변형이 빠름": "faster",
    "변형이 느림": "slower",
}


def cell_data(cell: dict, marks: list[str]) -> dict:
    """한 칸에서 화면이 쓰는 값만."""
    return {
        "median": cell["median"],
        "min": cell["min"],
        "max": cell["max"],
        "cost_usd": cell["cost_usd"],
        "bytes_scanned": cell.get("bytes_scanned"),
        "unstable": "불안정" in marks,
        "invalid": "무효" in marks,
    }


def engine_line(line: dict, directions: dict) -> dict:
    """엔진 비교 한 줄. confirmed_fastest는 ADR-032 방향 확정일 때만 있다."""
    found = directions.get((line["scale"], line["query"], line["mode"]))
    confirmed = found["fastest"] if found else None
    if confirmed != line["fastest"]:
        confirmed = None
    return {
        "scale": line["scale"],
        "query": line["query"],
        "mode": line["mode"],
        "runs": {
            name: cell_data(cell, cell["marks"]) for name, cell in line["cells"].items()
        },
        "lowest_median": line["fastest"],
        "confirmed_fastest": confirmed,
        "round_ratios": found["ratios"] if confirmed else None,
    }


def layout_line(line: dict, directions: dict) -> dict:
    """레이아웃 실험 한 줄. 불안정 칸은 방향이 확정됐을 때만 결론을 쓴다 (ADR-032)."""
    unstable = "불안정" in line["marks"]
    confirmed = any(mark.startswith("방향 확정") for mark in line["marks"])
    if "무효" in line["marks"] or (unstable and not confirmed):
        verdict = "not confirmed"
    else:
        verdict = VERDICTS[line["verdict"]]
    return {
        "experiment": line["experiment"],
        "engine": line["engine"],
        "scale": line["scale"],
        "mode": line["mode"],
        "base": side_data(line["base"]),
        "variant": side_data(line["variant"]),
        "ratio": line["ratio"],
        "verdict": verdict,
        "unstable": unstable,
        "round_ratios": directions[layout_key(line)]["ratios"] if confirmed else None,
    }


def side_data(side: dict) -> dict:
    """실험의 기준 또는 변형 한쪽."""
    return {
        "layout": side["layout"],
        "query": side["query"],
        "median": side["median"],
        "min": side["min"],
        "max": side["max"],
        "bytes_scanned": side.get("bytes_scanned"),
    }


def build_data() -> dict:
    """결과 파일을 읽어 JSON에 쓸 내용을 만든다."""

    def records(prefix: str) -> list[dict]:
        return read_jsonl(sorted(RESULTS_DIR.glob(f"{prefix}*.jsonl")))

    rows = [r for engine in ("duckdb", "athena", "postgres") for r in records(engine)]
    invalid = invalid_marks(verdicts_between(records("consistency_"), SINCE, None))
    unstable = unstable_marks(verdicts_between(records("repro_"), SINCE, None))
    rounds = [read_round(path, REPO_ROOT) for path in ROUND_FILES]

    engine_runs = latest_engine_runs(engine_rows(rows, SINCE))
    engines = main_table(engine_runs, invalid, unstable)
    engine_dirs = engine_directions(rounds)

    layouts = experiment_rows(
        latest_runs(measurement_rows(rows, SINCE)), invalid, unstable
    )
    layout_dirs = layout_directions(rounds)
    add_layout_marks(layouts, layout_dirs)

    return {
        "since": SINCE,
        "engines": [engine_line(line, engine_dirs) for line in engines],
        "layouts": [layout_line(line, layout_dirs) for line in layouts],
    }


def main() -> None:
    data = build_data()
    text = json.dumps(data, ensure_ascii=False, indent=1) + "\n"
    OUTPUT_FILE.write_text(text, encoding="utf-8")
    print(
        f"{OUTPUT_FILE} (엔진 {len(data['engines'])}줄, 레이아웃 {len(data['layouts'])}줄)"
    )


if __name__ == "__main__":
    main()
