"""6단계 엔진 비교 결과 → 마크다운 표 + 규모별 그래프 (CLAUDE.md §5-8: 수치를 손으로 옮기지 않는다).

bench/results/의 결과 파일만 읽어 bench/report/output/에 쓴다. 손으로 고치지 않고 다시 만든다.
- phase6_engines.md: 조건 칸, 주 엔진 비교(DuckDB·Athena·PG 힙·인덱스), Snowflake 기준값(이전 구조, 따로),
  PG 기본값 vs ADR-028 설정, DuckDB 로컬 vs S3(네트워크 몫), PG 적재·인덱스, PG EXPLAIN 파일 목록
  손익분기(계속 켜 둔 EC2 vs Athena, 가정은 bench/config/breakeven.toml)
- phase6_<규모>.png: 쿼리별 엔진 웜 중앙값, phase6_<규모>_cold.png: 콜드 중앙값 (로그 축, 최소~최대)
계산은 engine_calc.py (칸·판정은 layout_calc.py와 같다), 표 조각은 engine_markdown.py.

사용법:
    python bench/report/engine_report.py                           # 칸마다 가장 최근 실행
    python bench/report/engine_report.py --since 20261210T000000Z   # 한 EC2 세션으로 좁히기 (Snowflake 기준값은 항상 포함)
    python bench/report/engine_report.py --until 20261210T060000Z   # 이 run_id 전까지만 (진단용 추가 회차 빼기)
    python bench/report/engine_report.py --rounds r1.txt r2.txt r3.txt   # 회차 목록으로 "가장 빠름" 방향 확정 판정 (ADR-032)
    2차 (ADR-033)는 layout_report.py와 같이 --since, --rounds r2.txt r3.txt, --out bench/report/output/second_round를 준다.
"""

import argparse
import subprocess
import tomllib
from datetime import UTC, datetime
from pathlib import Path

from direction import add_engine_marks, engine_directions, read_round
from engine_calc import (
    MAIN_RUNS,
    PG_PAIRS,
    S3_PAIRS,
    breakeven_table,
    conditions,
    engine_rows,
    latest_engine_runs,
    main_table,
    pair_table,
    pg_load_summary,
)
from engine_markdown import (
    breakeven_section,
    conditions_section,
    main_section,
    pair_section,
    pg_load_section,
    snowflake_section,
)
from layout_calc import invalid_marks, read_jsonl, unstable_marks, verdicts_between

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = REPO_ROOT / "bench" / "results"
OUTPUT_DIR = REPO_ROOT / "bench" / "report" / "output"
BREAKEVEN_CONFIG = REPO_ROOT / "bench" / "config" / "breakeven.toml"
# 엔진 색: dataviz 기준 팔레트 1~4번 (색약 구분 통과. 2~4번은 흰 바탕 대비가 3:1 미만이라 범례와 표로 보완)
COLORS = dict(zip(MAIN_RUNS, ["#257de0", "#f47230", "#00b894", "#f2a600"], strict=True))
TEXT_COLOR = "#191919"
MUTED_COLOR = "#666666"


# ---------- 그래프 ----------


def draw_scale(scale: str, mode: str, lines: list[dict], out: Path) -> None:
    """한 규모·모드의 중앙값: 쿼리마다 엔진 막대 (로그 축, 오차 막대 = 최소~최대)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    picked = [line for line in lines if line["scale"] == scale and line["mode"] == mode]
    fig, ax = plt.subplots(figsize=(max(6, 1.3 * len(picked)), 4))
    width = 0.8 / len(MAIN_RUNS)
    for index, name in enumerate(MAIN_RUNS):
        xs, medians, low, high = [], [], [], []
        for x, line in enumerate(picked):
            c = line["cells"].get(name)
            if c:
                xs.append(x - 0.4 + width * (index + 0.5))
                medians.append(c["median"])
                low.append(c["median"] - c["min"])
                high.append(c["max"] - c["median"])
        if xs:
            ax.bar(xs, medians, width - 0.02, color=COLORS[name], label=name)
            ax.errorbar(
                xs, medians, yerr=[low, high], fmt="none", ecolor=MUTED_COLOR, lw=0.8
            )
        # 실행 제한을 넘은 칸은 시간이 없다. 제한까지 빈 막대를 그리고 "넘음"이라고 적는다 (ADR-033 결정 8)
        for x, line in enumerate(picked):
            over = line["over_limit"].get(name)
            if over:
                limit = over["limit_seconds"]
                position = x - 0.4 + width * (index + 0.5)
                ax.bar(
                    [position],
                    [limit],
                    width - 0.02,
                    fill=False,
                    edgecolor=COLORS[name],
                    hatch="//",
                )
                ax.text(
                    position,
                    limit,
                    f">{limit // 60} min",
                    ha="center",
                    va="bottom",
                    fontsize=7,
                )
    ax.set_yscale("log")
    ax.set_xticks(
        range(len(picked)),
        [line["query"].split("_")[0] for line in picked],
        fontsize=8,
        color=TEXT_COLOR,
    )
    ax.set_ylabel(f"seconds, {mode} median (log)", fontsize=8, color=MUTED_COLOR)
    ax.set_title(
        f"engines on silver_day · {scale} · {mode}", fontsize=10, color=TEXT_COLOR
    )
    ax.spines[["top", "right"]].set_visible(False)
    ax.grid(axis="y", color="#e5e5e5", lw=0.6)
    ax.set_axisbelow(True)
    ax.legend(fontsize=7, frameon=False, ncols=2)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


# ---------- 실행 ----------


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", type=Path, default=RESULTS_DIR)
    parser.add_argument(
        "--since", help="이 run_id 이후의 정식 측정만 (Snowflake 기준값은 항상 포함)"
    )
    parser.add_argument(
        "--until",
        help="이 run_id 전까지의 정식 측정만 (그 run_id는 빠짐, 진단용 회차 제외)",
    )
    parser.add_argument(
        "--rounds",
        type=Path,
        nargs="+",
        help="회차 목록 파일들 (한 줄에 결과 파일 하나). 주면 가장 빠른 실행의 방향 확정을 판정한다 (ADR-032)",
    )
    parser.add_argument("--out", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()

    def files(prefix: str, suffix: str = ".jsonl") -> list[Path]:
        return sorted(args.results.glob(f"{prefix}*{suffix}"))

    skip = ("consistency_", "repro_", "files_", "explain_", "postgres_load_")
    measurement_files = [p for p in files("") if not p.name.startswith(skip)]
    runs = latest_engine_runs(
        engine_rows(read_jsonl(measurement_files), args.since, args.until)
    )
    invalid = invalid_marks(
        verdicts_between(read_jsonl(files("consistency_")), args.since, args.until)
    )
    unstable = unstable_marks(
        verdicts_between(read_jsonl(files("repro_")), args.since, args.until)
    )
    lines = main_table(runs, invalid, unstable)
    if args.rounds:
        rounds = [read_round(path, REPO_ROOT) for path in args.rounds]
        add_engine_marks(lines, engine_directions(rounds))

    git_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.strip()
    out = [
        "# 6단계 엔진 비교 결과",
        "",
        f"> 자동 생성 (`bench/report/engine_report.py`, {datetime.now(UTC):%Y-%m-%d %H:%M} UTC, git `{git_sha[:7]}`"
        f"{', since ' + args.since if args.since else ''}"
        f"{', until ' + args.until if args.until else ''}). 손으로 고치지 않는다.",
        "",
        "- 테이블 고정(silver_day), 엔진만 바꿈 (CLAUDE.md §5-9). 실행 이름·규모마다 가장 최근 실행, 대표값 = 중앙값.",
        "- 판정: 차이가 재현성 임계값(로컬 5% 또는 0.05초, Athena 15% 또는 0.5초) 안이면 **차이 없음** (ADR-030).",
        "- **10분 초과** = 실행 제한을 넘어 멈춘 칸. 시간·비용이 없고 가장 빠름 비교에서 빠진다 (ADR-033 결정 8).",
        "- 표시: **무효** = 정합성 mismatch·unstable, **불안정** = 재현성 판정 실패. 표시된 칸으로는 결론을 내지 않는다.",
        '- 가장 빠름 칸의 **방향 확정** = 모든 회차에서 같은 실행이 가장 빨랐고 두 번째보다 1.3배 이상 빨랐다. 불안정 칸이 섞여 있어도 "가장 빠름"은 결론으로 쓴다 (ADR-032). 범위는 회차별 격차.',
        "",
    ]
    out += conditions_section(conditions(runs))
    out += main_section(lines)
    out += snowflake_section(runs)
    out += pair_section(
        "PG 기본값 vs ADR-028 설정 (설정이 실행 계획을 바꾼 사례, ADR-030 결정 3)",
        pair_table(runs, PG_PAIRS, "postgres"),
        False,
    )
    out += pair_section(
        "DuckDB 로컬 사본 vs S3 직접 읽기 (네트워크 몫, ADR-011)",
        pair_table(runs, S3_PAIRS, "duckdb"),
        True,
    )
    breakeven = tomllib.loads(BREAKEVEN_CONFIG.read_text(encoding="utf-8"))
    out += breakeven_section(breakeven_table(lines, breakeven), breakeven)
    out += pg_load_section(
        pg_load_summary(read_jsonl(files("postgres_load_"))),
        [p.name for p in files("explain_pg_", ".txt")],
    )

    args.out.mkdir(parents=True, exist_ok=True)
    report = args.out / "phase6_engines.md"
    report.write_text("\n".join(out) + "\n", encoding="utf-8")
    for scale in sorted({line["scale"] for line in lines}):
        draw_scale(scale, "warm", lines, args.out / f"phase6_{scale}.png")
        draw_scale(scale, "cold", lines, args.out / f"phase6_{scale}_cold.png")
    print(f"{report} (엔진 비교 {len(lines)}줄)")


if __name__ == "__main__":
    main()
