"""5단계 레이아웃 실험 결과 → 마크다운 표 + 실험별 그래프 (CLAUDE.md §5-8: 수치를 손으로 옮기지 않는다).

bench/results/의 결과 파일만 읽어 bench/report/output/에 쓴다. 손으로 고치지 않고 다시 만든다.
- phase5_layout.md: 실험별 "기준 vs 변형" 표(중앙값·최소~최대, 비율, 판정, 무효·불안정 표시, Athena 스캔·비용),
  근거 표(파일·행 그룹 구조 files_*, DuckDB 프로파일 explain_duckdb_*)
- phase5_<실험>.png: 실험별 막대그래프 (엔진 × 규모마다 한 칸, 웜·콜드 중앙값과 최소~최대)
계산은 layout_calc.py에 있다.

사용법:
    python bench/report/layout_report.py                          # 모든 정식 결과, 칸마다 가장 최근 실행
    python bench/report/layout_report.py --since 20261210T000000Z  # 이 run_id 이후만 (한 EC2 세션으로 좁히기)
    python bench/report/layout_report.py --until 20261210T060000Z  # 이 run_id 전까지만 (진단용 추가 회차 빼기)
    python bench/report/layout_report.py --rounds r1.txt r2.txt r3.txt  # 회차 목록으로 방향 확정 판정 (ADR-032)
    # 2차 (ADR-033): 1회차는 예열이라 --rounds에 넣지 않고, 1차 결과를 덮지 않게 다른 폴더에 쓴다
    python bench/report/layout_report.py --since <2차 첫 run_id> --rounds r2.txt r3.txt --out bench/report/output/second_round
"""

import argparse
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from direction import add_layout_marks, layout_directions, read_round
from layout_calc import (
    experiment_rows,
    file_structure_summary,
    invalid_marks,
    latest_runs,
    measurement_rows,
    profile_summary,
    read_jsonl,
    unstable_marks,
    verdicts_between,
)
from layout_experiments import EXPERIMENTS

REPO_ROOT = Path(__file__).resolve().parents[2]
RESULTS_DIR = REPO_ROOT / "bench" / "results"
OUTPUT_DIR = REPO_ROOT / "bench" / "report" / "output"
# 두 계열(기준·변형)의 색. dataviz 기준 팔레트 1·2번 (검증: 색약 구분 통과, 주황은 흰 바탕 대비 2.9:1이라
# 막대마다 값을 직접 쓰고 같은 값을 표로도 낸다).
BASE_COLOR = "#257de0"
VARIANT_COLOR = "#f47230"
TEXT_COLOR = "#191919"
MUTED_COLOR = "#666666"


# ---------- 마크다운 ----------


def seconds_text(c: dict) -> str:
    return f"{c['median']:.3f} ({c['min']:.3f}~{c['max']:.3f})"


def experiment_table(lines: list[dict]) -> list[str]:
    out = [
        "| 엔진 | 규모 | 모드 | 기준 | 변형 | 기준 초 (최소~최대) | 변형 초 (최소~최대) | 변형/기준 | 판정 | 표시 | 스캔 MB 기준→변형 |",
        "|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for line in lines:
        base, variant = line["base"], line["variant"]
        scan = ""
        if "bytes_scanned" in base:
            scan = f"{base['bytes_scanned'] / 1e6:,.1f} → {variant['bytes_scanned'] / 1e6:,.1f}"
        out.append(
            f"| {line['engine']} | {line['scale']} | {line['mode']} "
            f"| `{base['layout']}` {base['query']} | `{variant['layout']}` {variant['query']} "
            f"| {seconds_text(base)} | {seconds_text(variant)} "
            f"| {line['ratio']:.2f}× | {line['verdict']} | {', '.join(line['marks'])} | {scan} |"
        )
    return out


def evidence_tables(files: list[dict], profiles: list[dict]) -> list[str]:
    out = ["## 근거: 파일·행 그룹 구조 (`files_*`)", ""]
    if files:
        out += [
            "| 레이아웃 | 규모 | 테이블 | 파일 | 행 그룹 | 바이트 | 행 그룹당 행 수 (최소~최대) |",
            "|---|---|---|---|---|---|---|",
        ]
        for f in files:
            out.append(
                f"| `{f['layout']}` | {f['scale']} | {f['table']} | {f['files']} | {f['row_groups']} "
                f"| {f['bytes']:,} | {f['min_rows_per_row_group']:,}~{f['max_rows_per_row_group']:,} |"
            )
    else:
        out.append("(기록 없음)")
    out += ["", "## 근거: DuckDB 쿼리 프로파일 (`explain_duckdb_*`)", ""]
    if profiles:
        out += [
            "| 레이아웃 | 규모 | 쿼리 | 스캔 연산자 | 읽은 파일 | 스캔이 내보낸 행 |",
            "|---|---|---|---|---|---|",
        ]
        for p in profiles:
            files_read = "-" if p["files_read"] is None else f"{p['files_read']:,}"
            out.append(
                f"| `{p['layout']}` | {p['scale']} | {p['query']} | {p['scans']} "
                f"| {files_read} | {p['rows_out']:,} |"
            )
    else:
        out.append("(기록 없음)")
    return out


def markdown(lines, runs, files, profiles, since, until, git_sha) -> str:
    out = [
        "# 5단계 레이아웃 실험 결과",
        "",
        f"> 자동 생성 (`bench/report/layout_report.py`, {datetime.now(UTC):%Y-%m-%d %H:%M} UTC, "
        f"git `{git_sha[:7]}`{', since ' + since if since else ''}{', until ' + until if until else ''}). 손으로 고치지 않는다.",
        "",
        "- 정식 측정(EC2)만, (엔진, 레이아웃, 규모)마다 가장 최근 실행. 대표값 = 중앙값.",
        "- 판정: 두 중앙값 차이가 재현성 임계값(DuckDB 5% 또는 0.05초, Athena 15% 또는 0.5초) 안이면 **차이 없음** (ADR-030).",
        "- 표시: **무효** = 정합성 판정 mismatch·unstable, **불안정** = 재현성 판정 실패. 표시된 칸으로는 결론을 내지 않는다.",
        "- 예외: **방향 확정** = 불안정 칸이지만 모든 회차에서 비율이 1.3배 이상(또는 1/1.3 이하)으로 같은 쪽. 어느 쪽이 빠른지만 결론으로 쓰고, 크기는 회차별 범위로만 적는다 (ADR-032).",
        "",
        "사용한 실행: "
        + ", ".join(
            f"{engine}/{layout}/{scale} `{rows[0]['run_id']}`"
            for (engine, layout, scale), rows in sorted(runs.items())
        ),
        "",
    ]
    for experiment in EXPERIMENTS:
        picked = [line for line in lines if line["experiment"] == experiment["id"]]
        out += [f"## {experiment['id']}: {experiment['title']}", ""]
        if not picked:
            out += ["(기준·변형 측정이 아직 없음)", ""]
            continue
        out += experiment_table(picked)
        out += ["", f"![{experiment['id']}](phase5_{experiment['id']}.png)", ""]
    out += evidence_tables(files, profiles)
    return "\n".join(out) + "\n"


# ---------- 그래프 ----------


def short_query(query: str) -> str:
    return query.split("_")[0]  # q7a_all_columns → q7a


def x_label(line: dict) -> str:
    """쿼리가 같은 쌍(E1·E2·E5)은 쿼리와 모드, 쿼리가 다른 쌍(E4)은 모드만 (쿼리는 범례에)."""
    if line["base"]["query"] == line["variant"]["query"]:
        return f"{short_query(line['base']['query'])} {line['mode']}"
    return line["mode"]


def legend_label(picked: list[dict], side: str) -> str:
    """범례: 레이아웃, 그리고 쌍마다 쿼리가 다르면(E4) 쿼리도."""
    first = picked[0]
    label = first[side]["layout"]
    if first["base"]["query"] != first["variant"]["query"]:
        label += " " + short_query(first[side]["query"])
    return label


def draw_experiment(experiment_id: str, lines: list[dict], out: Path) -> None:
    """엔진 × 규모마다 한 칸. 칸 안에서 (쿼리 쌍, 모드)마다 기준·변형 막대 두 개."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    panels = sorted({(line["engine"], line["scale"]) for line in lines})
    fig, axes = plt.subplots(
        1, len(panels), figsize=(4.8 * len(panels), 3.8), squeeze=False
    )
    for ax, (engine, scale) in zip(axes[0], panels, strict=True):
        picked = [
            line
            for line in lines
            if line["engine"] == engine and line["scale"] == scale
        ]
        labels = [x_label(line) for line in picked]
        x = range(len(picked))
        width = 0.38
        for offset, side, color, name in [
            (-width / 2, "base", BASE_COLOR, legend_label(picked, "base")),
            (width / 2, "variant", VARIANT_COLOR, legend_label(picked, "variant")),
        ]:
            medians = [line[side]["median"] for line in picked]
            low = [line[side]["median"] - line[side]["min"] for line in picked]
            high = [line[side]["max"] - line[side]["median"] for line in picked]
            positions = [i + offset for i in x]
            ax.bar(positions, medians, width - 0.02, color=color, label=name)
            ax.errorbar(
                positions,
                medians,
                yerr=[low, high],
                fmt="none",
                ecolor=MUTED_COLOR,
                lw=1,
            )
            # 값 글자는 최대값 위에 둔다 (오차 막대와 겹치지 않게)
            tops = [line[side]["max"] for line in picked]
            for pos, value, top in zip(positions, medians, tops, strict=True):
                ax.annotate(
                    f"{value:.2f}",
                    (pos, top),
                    ha="center",
                    va="bottom",
                    xytext=(0, 3),
                    textcoords="offset points",
                    fontsize=8,
                    color=TEXT_COLOR,
                )
        ax.set_xticks(list(x), labels, fontsize=8, color=TEXT_COLOR)
        ax.set_title(
            f"{experiment_id} · {engine} · {scale}", fontsize=10, color=TEXT_COLOR
        )
        ax.set_ylabel("seconds (median, min-max)", fontsize=8, color=MUTED_COLOR)
        ax.spines[["top", "right"]].set_visible(False)
        ax.grid(axis="y", color="#e5e5e5", lw=0.6)
        ax.set_axisbelow(True)
        ax.legend(fontsize=8, frameon=False)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    plt.close(fig)


# ---------- 실행 ----------


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--results", type=Path, default=RESULTS_DIR)
    parser.add_argument("--since", help="이 run_id(예: 20261210T000000Z) 이후의 측정만")
    parser.add_argument(
        "--until", help="이 run_id 전까지의 측정만 (그 run_id는 빠짐, 진단용 회차 제외)"
    )
    parser.add_argument(
        "--rounds",
        type=Path,
        nargs="+",
        help="회차 목록 파일들 (한 줄에 결과 파일 하나). 주면 불안정 칸의 방향 확정을 판정한다 (ADR-032)",
    )
    parser.add_argument("--out", type=Path, default=OUTPUT_DIR)
    args = parser.parse_args()

    def files(prefix: str) -> list[Path]:
        return sorted(args.results.glob(f"{prefix}*.jsonl"))

    measurement_files = [
        p
        for p in files("")
        if not p.name.startswith(("consistency_", "repro_", "files_", "explain_"))
    ]
    rows = measurement_rows(read_jsonl(measurement_files), args.since, args.until)
    runs = latest_runs(rows)
    lines = experiment_rows(
        runs,
        invalid_marks(
            verdicts_between(read_jsonl(files("consistency_")), args.since, args.until)
        ),
        unstable_marks(
            verdicts_between(read_jsonl(files("repro_")), args.since, args.until)
        ),
    )
    if args.rounds:
        rounds = [read_round(path, REPO_ROOT) for path in args.rounds]
        add_layout_marks(lines, layout_directions(rounds))
    structure = file_structure_summary(read_jsonl(files("files_")))
    profiles = profile_summary(read_jsonl(files("explain_duckdb_")))

    args.out.mkdir(parents=True, exist_ok=True)
    git_sha = subprocess.run(
        ["git", "rev-parse", "HEAD"], cwd=REPO_ROOT, capture_output=True, text=True
    ).stdout.strip()
    report = args.out / "phase5_layout.md"
    report.write_text(
        markdown(lines, runs, structure, profiles, args.since, args.until, git_sha),
        encoding="utf-8",
    )
    for experiment in EXPERIMENTS:
        picked = [line for line in lines if line["experiment"] == experiment["id"]]
        if picked:
            draw_experiment(
                experiment["id"], picked, args.out / f"phase5_{experiment['id']}.png"
            )
    print(f"{report} (표 {len(lines)}줄)")


if __name__ == "__main__":
    main()
