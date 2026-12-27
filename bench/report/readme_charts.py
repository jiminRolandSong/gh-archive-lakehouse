"""README "What I tested"의 그림 두 개를 그린다 (CLAUDE.md §5-8: 수치를 손으로 옮기지 않는다).

dashboard_data.py가 만든 dashboard.json만 읽는다. 그래서 숫자가 리포트·대시보드와 같다.
영어판과 한국어판(.ko.png)을 bench/report/output/second_round/에 만든다.
- readme_experiments: 실험마다 기준과 변형을 막대 두 개로 비교
- readme_engines: 데이터가 커질 때 DuckDB와 Athena의 시간

한글 글꼴이 필요하다 (apt-get install fonts-nanum).

사용법:
    python bench/report/dashboard_data.py
    python bench/report/readme_charts.py
"""

import json

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
from dashboard_data import OUTPUT_FILE
from readme_charts_text import ENGINE_PANELS, EXPERIMENT_PANELS, WORDS

OUTPUT_DIR = OUTPUT_FILE.parent
FILE_ENDINGS = {"en": ".png", "ko": ".ko.png"}

TEXT_COLOR = "#191919"
MUTED_COLOR = "#666666"
BASE_COLOR = "#b4b4b4"
VARIANT_COLOR = "#257de0"
ENGINE_COLORS = {
    "duckdb/silver_day": "#257de0",
    "athena/silver_day": "#f47230",
}
SCALES = ["S", "M", "L"]


def find_layout(data: dict, panel: dict) -> dict:
    """그림에 쓸 실험 한 줄. 불안정한 칸은 크기를 말할 수 없어서 쓰지 않는다 (ADR-032)."""
    keys = ("experiment", "engine", "scale", "mode")
    for line in data["layouts"]:
        same_cell = all(line[key] == panel[key] for key in keys)
        if same_cell and line["base"]["query"] == panel["query"]:
            if line["unstable"]:
                raise ValueError(f"불안정한 칸: {panel['experiment']}")
            return line
    raise ValueError(f"결과에 없는 칸: {panel['experiment']}")


def bar_values(line: dict, measure: str) -> list[float]:
    """기준과 변형의 값. scan은 MB, time은 초."""
    sides = [line["base"], line["variant"]]
    if measure == "scan":
        return [side["bytes_scanned"] / 1e6 for side in sides]
    return [side["median"] for side in sides]


def value_text(value: float, measure: str, words: dict) -> str:
    if measure == "scan":
        return f"{value:.1f} MB"
    digits = 2 if value < 5 else 1
    return f"{value:.{digits}f}{words['seconds']}"


def draw_experiments(data: dict, language: str) -> None:
    words = WORDS[language]
    fig, axes = plt.subplots(len(EXPERIMENT_PANELS), 1, figsize=(6, 8.6))
    for ax, panel in zip(axes, EXPERIMENT_PANELS, strict=True):
        text = panel[language]
        values = bar_values(find_layout(data, panel), panel["measure"])
        ax.barh([1, 0], values, height=0.72, color=[BASE_COLOR, VARIANT_COLOR])
        for y, value in zip([1, 0], values, strict=True):
            label = value_text(value, panel["measure"], words)
            ax.annotate(
                label, (value, y), (6, 0), textcoords="offset points", va="center"
            )
        ax.set_yticks([1, 0], [text["base"], text["variant"]])
        ax.set_xlim(0, max(values) * 1.28)
        ax.set_xticks([])
        ax.tick_params(length=0)
        ax.spines[["top", "right", "bottom"]].set_visible(False)
        ax.spines["left"].set_color(BASE_COLOR)
        ax.set_title(
            text["title"], x=0, ha="left", fontsize=14, fontweight="bold", pad=22
        )
        ax.annotate(
            text["measured"],
            (0, 1),
            (0, 6),
            xycoords="axes fraction",
            textcoords="offset points",
            fontsize=11.5,
            color=MUTED_COLOR,
        )
    fig.subplots_adjust(left=0.31, right=0.99, top=0.935, bottom=0.01, hspace=1.15)
    # 제목을 그림 왼쪽 끝에 맞춘다
    for ax in axes:
        left = -ax.get_position().x0 / ax.get_position().width + 0.02
        ax.title.set_x(left)
        ax.texts[-1].xy = (left, 1)
    save(fig, "readme_experiments", language)


def draw_engines(data: dict, language: str) -> None:
    words = WORDS[language]
    lines = {
        (line["scale"], line["query"], line["mode"]): line for line in data["engines"]
    }
    fig, axes = plt.subplots(1, 2, figsize=(6, 3.9))
    for ax, panel in zip(axes, ENGINE_PANELS, strict=True):
        for run, color in ENGINE_COLORS.items():
            cells = [
                lines[(scale, panel["query"], "cold")]["runs"][run] for scale in SCALES
            ]
            medians = [cell["median"] for cell in cells]
            ax.plot(
                range(3), medians, color=color, linewidth=2, label=words["engines"][run]
            )
            for x, cell in enumerate(cells):
                # 불안정한 칸은 속이 빈 점
                inside = "white" if cell["unstable"] else color
                ax.plot(
                    x,
                    cell["median"],
                    "o",
                    markersize=8,
                    color=color,
                    markerfacecolor=inside,
                )
            ax.annotate(
                value_text(medians[-1], "time", words),
                (2, medians[-1]),
                (0, 9),
                textcoords="offset points",
                ha="center",
            )
        ax.set_title(panel[language], loc="left", fontsize=13, fontweight="bold")
        ax.set_xticks(range(3), words["scales"])
        ax.set_xlim(-0.25, 2.4)
        ax.set_ylim(0, ax.get_ylim()[1] * 1.12)
        ax.grid(axis="y", color="#e5e5e5", linewidth=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right", "left"]].set_visible(False)
        ax.tick_params(length=0, labelcolor=MUTED_COLOR)
    axes[0].set_ylabel(words["seconds_axis"], color=MUTED_COLOR)
    handles, labels = axes[0].get_legend_handles_labels()
    fig.legend(handles, labels, loc="upper left", ncols=2, frameon=False, fontsize=13)
    fig.text(0.02, 0.02, words["unstable_note"], fontsize=11, color=MUTED_COLOR)
    fig.tight_layout(rect=(0, 0.06, 1, 0.9), w_pad=2)
    save(fig, "readme_engines", language)


def save(fig, name: str, language: str) -> None:
    path = OUTPUT_DIR / f"{name}{FILE_ENDINGS[language]}"
    fig.savefig(path, dpi=200, facecolor="white")
    plt.close(fig)
    print(path)


def main() -> None:
    plt.rcParams.update(
        {"font.family": "NanumGothic", "font.size": 13, "text.color": TEXT_COLOR}
    )
    data = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))
    for language in FILE_ENDINGS:
        draw_experiments(data, language)
        draw_engines(data, language)


if __name__ == "__main__":
    main()
