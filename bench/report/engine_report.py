"""6단계 엔진 비교 결과 → 마크다운 표 + 규모별 그래프 (CLAUDE.md §5-8: 수치를 손으로 옮기지 않는다).

bench/results/의 결과 파일만 읽어 bench/report/output/에 쓴다. 손으로 고치지 않고 다시 만든다.
- phase6_engines.md: 조건 칸, 주 엔진 비교(DuckDB·Athena·PG 힙·인덱스), Snowflake 기준값(이전 구조, 따로),
  PG 기본값 vs ADR-028 설정, DuckDB 로컬 vs S3(네트워크 몫), PG 적재·인덱스, PG EXPLAIN 파일 목록
- phase6_<규모>.png: 쿼리별 엔진 웜 중앙값 (로그 축, 최소~최대)
계산은 engine_calc.py (칸·판정은 layout_calc.py와 같다).

사용법:
    python bench/report/engine_report.py                           # 칸마다 가장 최근 실행
    python bench/report/engine_report.py --since 20261210T000000Z   # 한 EC2 세션으로 좁히기 (Snowflake 기준값은 항상 포함)
    python bench/report/engine_report.py --until 20261210T060000Z   # 이 run_id 전까지만 (진단용 추가 회차 빼기)
    python bench/report/engine_report.py --rounds r1.txt r2.txt r3.txt   # 회차 목록으로 "가장 빠름" 방향 확정 판정 (ADR-032)
"""

import argparse
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from direction import add_engine_marks, engine_directions, read_round
from engine_calc import (
    MAIN_RUNS,
    PG_PAIRS,
    S3_PAIRS,
    SNOWFLAKE_RUN,
    conditions,
    engine_rows,
    latest_engine_runs,
    main_table,
    network_share,
    pair_table,
    pg_load_summary,
)
from layout_calc import cell, invalid_marks, read_jsonl, unstable_marks

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = REPO_ROOT / "bench" / "results"
OUTPUT_DIR = REPO_ROOT / "bench" / "report" / "output"
# 엔진 색: dataviz 기준 팔레트 1~4번 (색약 구분 통과. 2~4번은 흰 바탕 대비가 3:1 미만이라 범례와 표로 보완)
COLORS = dict(zip(MAIN_RUNS, ["#257de0", "#f47230", "#00b894", "#f2a600"], strict=True))
TEXT_COLOR = "#191919"
MUTED_COLOR = "#666666"


# ---------- 마크다운 ----------


def cell_text(c: dict | None) -> str:
    if c is None:
        return "-"
    text = f"{c['median']:.3f} ({c['min']:.3f}~{c['max']:.3f}) · ${c['cost_usd']:.6f}"
    if "bytes_scanned" in c:
        text += f" · {c['bytes_scanned'] / 1e6:,.1f}MB"
    if c.get("marks"):
        text += f" **{', '.join(c['marks'])}**"
    return text


def main_section(lines: list[dict]) -> list[str]:
    out = [
        "## 엔진 비교 (silver_day, 초 중앙값 (최소~최대) · 쿼리당 비용 · Athena 스캔)",
        "",
    ]
    if not lines:
        return out + ["(측정 없음)", ""]
    for scale in sorted(
        {line["scale"] for line in lines}, key=["XS", "S", "M", "L"].index
    ):
        for mode in ["cold", "warm"]:
            picked = [
                line
                for line in lines
                if line["scale"] == scale and line["mode"] == mode
            ]
            if not picked:
                continue
            out += [f"### {scale} · {mode}", ""]
            out.append(
                "| 쿼리 | " + " | ".join(f"`{n}`" for n in MAIN_RUNS) + " | 가장 빠름 |"
            )
            out.append("|---" * (len(MAIN_RUNS) + 2) + "|")
            for line in picked:
                cells = " | ".join(cell_text(line["cells"].get(n)) for n in MAIN_RUNS)
                fastest = f"`{line['fastest']}`"
                if line.get("fastest_note"):
                    fastest += f" · {line['fastest_note']}"
                out.append(f"| {line['query']} | {cells} | {fastest} |")
            out += ["", f"![{scale}](phase6_{scale}.png)" if mode == "warm" else "", ""]
    return out


def snowflake_section(runs: dict) -> list[str]:
    out = [
        "## 이전 구조: Snowflake 네이티브 기준값 (엔진 비교 표와 따로, CLAUDE.md §5-13)",
        "",
    ]
    snow = runs.get((SNOWFLAKE_RUN, "M"), [])
    if not snow:
        return out + ["(기록 없음)", ""]
    out += [
        f"보관 결과 `{snow[0]['run_id']}` ({snow[0].get('hardware', '')}). 2026-11-29 제거, 다시 잴 수 없음 (ADR-027).",
        "",
        "| 쿼리 | 모드 | 초 중앙값 (최소~최대) · 비용 · 스캔 |",
        "|---|---|---|",
    ]
    for query in sorted({r["query"] for r in snow}):
        for mode in ["cold", "warm"]:
            c = cell(snow, query, mode)
            if c:
                out.append(f"| {query} | {mode} | {cell_text(c)} |")
    return out + [""]


def pair_section(title: str, lines: list[dict], with_network: bool) -> list[str]:
    out = [f"## {title}", ""]
    if not lines:
        return out + ["(측정 없음)", ""]
    extra = " | 네트워크 몫 |" if with_network else " |"
    out += [
        "| 기준 | 비교 | 규모 | 쿼리 | 모드 | 기준 초 | 비교 초 | 비교/기준 | 판정"
        + extra,
        "|---" * (10 if with_network else 9) + "|",
    ]
    for line in lines:
        row = (
            f"| `{line['base_run']}` | `{line['other_run']}` | {line['scale']} | {line['query']} | {line['mode']} "
            f"| {line['base']['median']:.3f} | {line['other']['median']:.3f} | {line['ratio']:.2f}× "
            f"| {line['verdict'].replace('변형이', '비교가')}"
        )
        if with_network:
            share = network_share(line["base"]["median"], line["other"]["median"])
            row += f" | {'-' if share is None else f'{share:.0%}'}"
        out.append(row + " |")
    return out + [""]


def conditions_section(rows: list[dict]) -> list[str]:
    out = ["## 조건 (엔진마다 실행 위치·과금 방식이 다르다, 설계 §0)", ""]
    out += [
        "| 실행 | 엔진 버전 | 하드웨어 | 데이터 위치 | 비용 기준 |",
        "|---|---|---|---|---|",
    ]
    for r in rows:
        out.append(
            f"| `{r['run']}` | {r['engine_version']} | {r['hardware']} | {r['data_location']} | {r['cost_basis']} |"
        )
    return out + [""]


def pg_load_section(records: list[dict], explain_files: list[str]) -> list[str]:
    out = ["## PostgreSQL 적재·인덱스 (CLAUDE.md §5-12)", ""]
    if records:
        out += [
            "| 규모 | PG 레이아웃 | 단계 | 대상 | 행 | 시간 (초) | 크기 (바이트) |",
            "|---|---|---|---|---|---|---|",
        ]
        for r in records:
            if r["step"] == "load":
                seconds = (
                    r["export_csv_seconds"]
                    + r["copy_seconds"]
                    + r["vacuum_analyze_seconds"]
                )
                detail = (
                    r["table"],
                    f"{r['rows']:,}",
                    f"{seconds:.1f} (CSV {r['export_csv_seconds']:.1f} + COPY {r['copy_seconds']:.1f} + VACUUM {r['vacuum_analyze_seconds']:.1f})",
                    f"{r['table_bytes']:,}",
                )
            else:
                detail = (
                    r["index"],
                    "",
                    f"{r['create_seconds']:.1f}",
                    f"{r['index_bytes']:,}",
                )
            out.append(
                f"| {r['scale']} | {r['pg_layout']} | {r['step']} | "
                + " | ".join(detail)
                + " |"
            )
    else:
        out.append("(기록 없음)")
    out += [
        "",
        "PG 실행 계획 (EXPLAIN ANALYZE, BUFFERS, SETTINGS): "
        + (", ".join(f"`{f}`" for f in explain_files) or "(없음)"),
        "",
    ]
    return out


# ---------- 그래프 ----------


def draw_scale(scale: str, lines: list[dict], out: Path) -> None:
    """한 규모의 웜 중앙값: 쿼리마다 엔진 막대 (로그 축, 오차 막대 = 최소~최대)."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    picked = [
        line for line in lines if line["scale"] == scale and line["mode"] == "warm"
    ]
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
    ax.set_yscale("log")
    ax.set_xticks(
        range(len(picked)),
        [line["query"].split("_")[0] for line in picked],
        fontsize=8,
        color=TEXT_COLOR,
    )
    ax.set_ylabel("seconds, warm median (log)", fontsize=8, color=MUTED_COLOR)
    ax.set_title(f"engines on silver_day · {scale}", fontsize=10, color=TEXT_COLOR)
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
    invalid = invalid_marks(read_jsonl(files("consistency_")))
    unstable = unstable_marks(read_jsonl(files("repro_")))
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
    out += pg_load_section(
        pg_load_summary(read_jsonl(files("postgres_load_"))),
        [p.name for p in files("explain_pg_", ".txt")],
    )

    args.out.mkdir(parents=True, exist_ok=True)
    report = args.out / "phase6_engines.md"
    report.write_text("\n".join(out) + "\n", encoding="utf-8")
    for scale in sorted({line["scale"] for line in lines}):
        draw_scale(scale, lines, args.out / f"phase6_{scale}.png")
    print(f"{report} (엔진 비교 {len(lines)}줄)")


if __name__ == "__main__":
    main()
