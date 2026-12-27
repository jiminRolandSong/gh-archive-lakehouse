"""대시보드의 Benchmark 탭 (ADR-035). streamlit_app.py가 render()를 부른다.

저장소에 있는 bench/report/output/second_round/dashboard.json만 읽는다 (S3·쿼리 엔진 접속 없음).
그 파일은 bench/report/dashboard_data.py가 결과 파일에서 만든다.
화면의 측정값은 모두 그 파일에서 온다. 이 파일에 숫자를 손으로 적지 않는다 (CLAUDE.md §5-8).
"""

import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from streamlit_benchmark_text import (
    ATHENA,
    DUCKDB,
    ENGINE_NAMES,
    EXPERIMENTS,
    MODE_NAMES,
    QUERY_NAMES,
    RUN_NAMES,
    SCALE_NAMES,
)

DATA_FILE = Path(__file__).parent / "bench/report/output/second_round/dashboard.json"
REPO_URL = "https://github.com/jiminRolandSong/gh-archive-lakehouse/blob/main"

# 점 색: (밝은 화면, 어두운 화면). PostgreSQL 두 개는 같은 색이고, 겹쳐도 둘 다 보이게 크고 빈 점과 작고 찬 점으로 나눈다
BLUE = ("#257de0", "#338ced")
ORANGE = ("#f47230", "#e76624")
AQUA = ("#00b894", "#00a888")
BACKGROUND = ("#ffffff", "#191919")  # 겹친 점을 떼어 보이게 하는 테두리
RUN_STYLES = {
    "DuckDB": (BLUE, "circle", 12),
    "Athena": (ORANGE, "diamond", 12),
    "PostgreSQL": (AQUA, "square-open", 17),
    "PostgreSQL + indexes": (AQUA, "square", 10),
}


@st.cache_data
def read_results(modified: float) -> dict:
    """modified(파일 수정 시각)는 새로 배포됐을 때 캐시를 버리게 하는 값이다."""
    return json.loads(DATA_FILE.read_text(encoding="utf-8"))


# ── Text ──────────────────────────────────────────────────────────


def seconds_text(value: float) -> str:
    return f"{value:.2f} s" if value < 10 else f"{value:.1f} s"


def scan_text(value: float | None) -> str:
    return "" if value is None else f"{value / 1e6:,.1f} MB"


def range_text(ratios: list[float]) -> str:
    low, high = f"{min(ratios):.1f}", f"{max(ratios):.1f}"
    return f"{low}×" if low == high else f"{low}–{high}×"


def fastest_text(line: dict) -> str:
    """두 회차 모두 1.3배 넘게 앞섰을 때만 가장 빠른 엔진을 적는다 (ADR-032)."""
    if not line["confirmed_fastest"]:
        return "No clear winner"
    name = RUN_NAMES[line["confirmed_fastest"]]
    return f"{name} ({range_text(line['round_ratios'])})"


def verdict_text(line: dict) -> str:
    """불안정한 칸은 배수를 회차별 범위로만 적는다 (ADR-032)."""
    if line["verdict"] in ("no difference", "not confirmed"):
        return line["verdict"].capitalize()
    ratios = line["round_ratios"] or [line["ratio"]]
    if line["verdict"] == "faster":
        ratios = [1 / ratio for ratio in ratios]
    size = range_text(ratios) if len(ratios) > 1 else f"{ratios[0]:.1f}×"
    return f"{size} {line['verdict']}"


# ── Chart ─────────────────────────────────────────────────────────


def seconds_chart(points: pd.DataFrame, styles: dict, rows: list[str]):
    """가로축이 초(로그)인 점 그래프. 줄마다 비교 대상의 중앙값을 점으로, 최소~최대를 선으로 그린다.

    로그 축에는 0이 없어서 막대 길이가 뜻을 잃는다. 그래서 막대 대신 점을 쓴다.
    """
    # 범위가 좁으면 10배 간격 눈금이 한두 개뿐이라 2와 5도 넣는다
    narrow = points["max"].max() / points["min"].min() < 50
    steps = (1, 2, 5) if narrow else (1,)
    ticks = [step * 10.0**power for power in range(-3, 4) for step in steps]
    shade = 1 if st.context.theme.type == "dark" else 0
    fig = go.Figure()
    for name, (color, symbol, size) in styles.items():
        part = points[points["series"] == name]
        if part.empty:
            continue
        fig.add_scatter(
            x=part["median"],
            y=part["row"],
            name=name,
            mode="markers",
            marker=dict(
                color=color[shade],
                symbol=symbol,
                size=size,
                line=dict(color=BACKGROUND[shade], width=2),
            ),
            error_x=dict(
                array=part["max"] - part["median"],
                arrayminus=part["median"] - part["min"],
                color=color[shade],
                thickness=1.5,
                width=0,
            ),
            customdata=part[["min", "max"]],
            hovertemplate="%{y}<br>" + name + ": %{x:.3f} s"
            "<br>min %{customdata[0]:.3f}, max %{customdata[1]:.3f}<extra></extra>",
        )
    fig.update_xaxes(
        type="log",
        title="Seconds (log scale, lower is better)",
        tickvals=ticks,
        ticktext=[f"{tick:g}" for tick in ticks],
        showgrid=True,
    )
    fig.update_yaxes(
        title=None,
        categoryorder="array",
        categoryarray=rows,
        autorange="reversed",
        showgrid=True,
        automargin=True,
    )
    fig.update_layout(
        height=130 + 42 * len(rows),
        margin=dict(t=40, r=20),
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, title=None),
    )
    return fig


# ── Sections ──────────────────────────────────────────────────────


def find_layout(data: dict, experiment: str, engine: str, scale: str, mode: str):
    for line in data["layouts"]:
        key = (line["experiment"], line["engine"], line["scale"], line["mode"])
        if key == (experiment, engine, scale, mode):
            return line
    raise KeyError((experiment, engine, scale, mode))


def key_findings(data: dict) -> None:
    small = [line for line in data["engines"] if line["scale"] in ("S", "M")]
    duckdb_wins = sum(line["lowest_median"] == DUCKDB for line in small)
    month_scan = next(
        line
        for line in data["engines"]
        if (line["scale"], line["query"], line["mode"])
        == ("L", "q7a_all_columns", "cold")
    )
    sort = find_layout(data, "E3", "duckdb", "M", "cold")
    partition = find_layout(data, "E1", "athena", "M", "cold")

    left, right = st.columns(2)
    with left.container(border=True, height="stretch"):
        st.markdown("**Up to one week, DuckDB was almost always fastest**")
        st.markdown(f"### {duckdb_wins} of {len(small)}")
        st.caption(
            "Query, size and cache combinations on S and M where DuckDB had the lowest median."
        )
    with right.container(border=True, height="stretch"):
        st.markdown("**At one month, Athena was faster on heavy queries**")
        st.markdown(
            f"### {seconds_text(month_scan['runs'][ATHENA]['median'])} vs "
            f"{seconds_text(month_scan['runs'][DUCKDB]['median'])}"
        )
        st.caption(
            "Athena vs DuckDB, full scan on L, cold. DuckDB is limited by its one disk."
        )
    left, right = st.columns(2)
    with left.container(border=True, height="stretch"):
        st.markdown("**Sorting makes finding one repo much faster**")
        st.markdown(
            f"### {seconds_text(sort['base']['median'])} → "
            f"{seconds_text(sort['variant']['median'])}"
        )
        st.caption("DuckDB on M, cold. Sorted files let it skip almost all row groups.")
    with right.container(border=True, height="stretch"):
        st.markdown("**No partitions: same time, bigger bill**")
        st.markdown(
            f"### {scan_text(partition['base']['bytes_scanned'])} → "
            f"{scan_text(partition['variant']['bytes_scanned'])}"
        )
        st.caption("Scanned by Athena for a one-day query on M. Athena bills by scan.")


def engine_section(data: dict) -> None:
    st.subheader("Which engine is fastest?")
    st.caption(
        "Same table and same queries, only the engine changes. "
        "PostgreSQL was not measured on S, and only on Q1, Q5 and Q6 on L."
    )
    left, right = st.columns(2)
    scale = left.radio(
        "Data size",
        list(SCALE_NAMES),
        index=2,
        horizontal=True,
        format_func=SCALE_NAMES.get,
    )
    mode = right.radio(
        "Cache",
        list(MODE_NAMES),
        horizontal=True,
        format_func=MODE_NAMES.get,
    )
    lines = [
        line
        for line in data["engines"]
        if (line["scale"], line["mode"]) == (scale, mode)
    ]
    points, table = [], []
    for line in lines:
        query = QUERY_NAMES[line["query"]]
        row = {"Query": query, "Fastest": fastest_text(line)}
        for run, name in RUN_NAMES.items():
            cell = line["runs"].get(run)
            if not cell:
                continue
            points.append({"row": query, "series": name, **cell})
            row[name] = seconds_text(cell["median"]) + (
                " *" if cell["unstable"] else ""
            )
        row["Athena scan"] = scan_text(line["runs"][ATHENA]["bytes_scanned"])
        row["Athena cost"] = f"${line['runs'][ATHENA]['cost_usd']:.5f}"
        table.append(row)
    st.plotly_chart(
        seconds_chart(pd.DataFrame(points), RUN_STYLES, [r["Query"] for r in table]),
        width="stretch",
    )
    st.dataframe(
        pd.DataFrame(table).fillna("—"),
        column_config={"Fastest": st.column_config.TextColumn(width="medium")},
        width="stretch",
        hide_index=True,
    )
    st.caption(
        "Fastest: named only if the same engine led by more than 1.3× in both judged rounds "
        "(range of the two rounds in brackets). "
        "\\* Unstable: the two rounds differed by more than the threshold, "
        "so don't read the exact size of the gap."
    )


def layout_section(data: dict) -> None:
    st.subheader("How much does the table layout matter?")
    st.caption(
        "Same engine and same data, only the way the table is stored or read changes."
    )
    chosen = st.selectbox(
        "Experiment",
        list(EXPERIMENTS),
        format_func=lambda key: EXPERIMENTS[key]["title"],
    )
    info = EXPERIMENTS[chosen]
    lines = [line for line in data["layouts"] if line["experiment"] == chosen]
    styles = {
        info["base"]: (BLUE, "circle", 12),
        info["variant"]: (ORANGE, "diamond", 12),
    }
    several_queries = len({line["base"]["query"] for line in lines}) > 1

    points, table = [], []
    for line in lines:
        name = f"{ENGINE_NAMES[line['engine']]} · {line['scale']} · {line['mode']}"
        if several_queries:
            name += " · " + line["base"]["query"].split("_")[0].upper()
        row = {"Case": name}
        for side in ("base", "variant"):
            points.append({"row": name, "series": info[side], **line[side]})
            row[info[side]] = seconds_text(line[side]["median"])
        row["Result"] = verdict_text(line)
        if line["base"]["bytes_scanned"] is not None:
            row["Athena scan"] = (
                f"{scan_text(line['base']['bytes_scanned'])} → "
                f"{scan_text(line['variant']['bytes_scanned'])}"
            )
        table.append(row)

    st.markdown(f"**Why:** {info['why']}")
    st.plotly_chart(
        seconds_chart(pd.DataFrame(points), styles, [r["Case"] for r in table]),
        width="stretch",
    )
    st.dataframe(pd.DataFrame(table).fillna("—"), width="stretch", hide_index=True)
    st.caption(
        f"Result: “{info['variant']}” compared with “{info['base']}”. "
        "“No difference” means the gap is within the reproducibility threshold. "
        "“Not confirmed” means the rounds were too unstable to conclude anything."
    )


def render() -> None:
    st.header("Benchmark")
    st.markdown(
        "The same GitHub events and the same queries, measured while changing only the "
        "query engine or only the table layout. Fixed data from July 2026, "
        "Apache Iceberg on S3."
    )
    if not DATA_FILE.exists():
        st.error(f"Could not read {DATA_FILE.name}")
        return
    data = read_results(DATA_FILE.stat().st_mtime)
    key_findings(data)
    st.divider()
    engine_section(data)
    st.divider()
    layout_section(data)
    st.divider()
    st.markdown(
        "**How it was measured:** one EC2 m7i.xlarge (4 vCPU, 16 GB), December 2026. "
        "5 cold and 5 warm runs per cell, dots are medians and lines are min to max. "
        "The rules and predictions were written down before measuring. "
        "Even L fits in memory as Parquet, so this says nothing about data larger than memory.  \n"
        f"[Results and causes]({REPO_URL}/docs/phase5-6-second-round-results.en.md) · "
        f"[Predictions (Korean)]({REPO_URL}/bench/preregistration/2026-12-26.md) · "
        f"[Queries]({REPO_URL.replace('/blob/', '/tree/')}/bench/queries/v1)"
    )
