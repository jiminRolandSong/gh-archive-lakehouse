"""GH Archive 대시보드 (Streamlit). 매일 작업이 S3에 내보낸 파일만 읽는다 (ADR-026).

v1은 Snowflake 마트를 직접 조회했다. 지금은 매일 작업(MWAA Serverless)이
- s3://<lake>/exports/gold/{trending_repos,activity_trends,label_usage,manifest}.json
- s3://<lake>/exports/insights/latest.json, date=YYYY-MM-DD/insight.json (지난 날짜, ADR-037)
을 쓰고, 이 앱은 그 파일을 읽어 그린다. 쿼리 엔진·DB 연결이 없다.
Benchmark 탭만 저장소에 있는 측정 결과 파일을 읽는다 (streamlit_benchmark.py, ADR-035).

자격 증명 (읽기 전용 IAM 사용자 gh-archive-streamlit, exports/ 읽기만):
- Streamlit Community Cloud: 앱 Settings → Secrets 에 [aws] access_key_id, secret_access_key, bucket
- 노트북: AWS CLI 기본 자격 증명 + 환경 변수 LAKE_BUCKET
"""

import datetime as dt
import json
import os

import boto3
import pandas as pd
import plotly.express as px
import streamlit as st
from botocore.exceptions import ClientError

import streamlit_benchmark

REGION = "us-east-1"
GOLD_PREFIX = "exports/gold"
INSIGHT_PREFIX = "exports/insights"
# 이보다 앞선 글 중 11-29~12-04는 길이 제한에서 끊긴 채 저장돼 있어 고를 수 없게 한다 (ADR-037)
FIRST_INSIGHT_DATE = dt.date(2026, 12, 5)
CACHE_SECONDS = 600  # 매일 한 번 바뀌는 파일이라 10분이면 충분하다
BAR_COLOR = "#338ced"

st.set_page_config(
    page_title="GH Archive Analytics",
    page_icon="📊",
    layout="wide",
)

# ── S3 ─────────────────────────────────────────────────────────────


def aws_secrets() -> dict:
    try:
        return dict(st.secrets["aws"])
    except Exception:  # noqa: BLE001 — secrets 파일이 없거나 [aws]가 없으면 노트북 모드
        return {}


@st.cache_resource
def s3_client():
    secrets = aws_secrets()
    if secrets.get("access_key_id"):
        return boto3.client(
            "s3",
            region_name=REGION,
            aws_access_key_id=secrets["access_key_id"],
            aws_secret_access_key=secrets["secret_access_key"],
        )
    return boto3.client("s3", region_name=REGION)


def bucket() -> str | None:
    return aws_secrets().get("bucket") or os.getenv("LAKE_BUCKET")


@st.cache_data(ttl=CACHE_SECONDS)
def read_json(name: str, key: str):
    """S3 파일 하나를 읽는다. 실패하면 예외를 던진다 (예외는 캐시되지 않아 다음에 다시 읽는다)."""
    return json.loads(s3_client().get_object(Bucket=name, Key=key)["Body"].read())


def is_missing_file(error: Exception) -> bool:
    """파일이 없다는 뜻인지 본다. 앱의 키에는 목록 권한이 없어 S3가 없는 파일에도 AccessDenied를 준다."""
    return isinstance(error, ClientError) and error.response["Error"]["Code"] in (
        "NoSuchKey",
        "AccessDenied",
    )


def load_json(key: str, missing_message: str | None = None):
    """파일을 읽는다. missing_message를 주면 파일이 없을 때 오류 대신 그 안내를 보여 준다."""
    name = bucket()
    if not name:
        st.error(
            "Bucket is not configured (Streamlit secret aws.bucket or LAKE_BUCKET)."
        )
        return None
    try:
        return read_json(name, key)
    except Exception as e:  # noqa: BLE001 — 화면에 원인을 보여 주고 나머지 탭은 계속 그린다
        if missing_message and is_missing_file(e):
            st.info(missing_message)
        else:
            st.error(f"Could not read {key}: {type(e).__name__}")
        return None


def load_table(name: str) -> pd.DataFrame:
    rows = load_json(f"{GOLD_PREFIX}/{name}.json")
    return pd.DataFrame(rows or [])


# ── Charts ────────────────────────────────────────────────────────


def ranking_chart(df: pd.DataFrame, name: str, value: str, value_label: str):
    """순위 표를 가로 막대로 그린다. df는 1위가 첫 행이어야 한다."""
    fig = px.bar(df, x=value, y=name, orientation="h", text=value)
    fig.update_traces(
        marker_color=BAR_COLOR,
        texttemplate="%{x:,}",
        textposition="outside",
        cliponaxis=False,
        hovertemplate="%{y}<br>" + value_label + ": %{x:,}<extra></extra>",
    )
    fig.update_xaxes(title=value_label, tickformat=",")
    fig.update_yaxes(
        title=None,
        type="category",  # 라벨 이름이 "2024"처럼 숫자여도 이름으로 다룬다
        autorange="reversed",  # 1위를 맨 위에
        dtick=1,  # 자리가 좁아도 이름을 건너뛰지 않는다
        automargin=True,
    )
    # 동점이면 20행을 넘으므로 높이를 행 수에 맞춘다
    fig.update_layout(height=100 + 26 * len(df), margin=dict(t=10, r=60), bargap=0.3)
    return fig


def categories_by_volume(df: pd.DataFrame) -> list[str]:
    totals = df.groupby("event_category")["event_count"].sum()
    return list(totals.sort_values(ascending=False).index)


def event_count_chart(df: pd.DataFrame):
    """분류마다 작은 그래프 하나. 분류별 건수가 1,000배 넘게 달라 y축을 따로 쓴다."""
    fig = px.line(
        df,
        x="date_day",
        y="event_count",
        facet_col="event_category",
        facet_col_wrap=3,
        facet_row_spacing=0.1,
        facet_col_spacing=0.06,
        category_orders={"event_category": categories_by_volume(df)},
    )
    fig.update_traces(
        line=dict(color=BAR_COLOR, width=2),
        hovertemplate="%{x|%b %d}: %{y:,}<extra></extra>",
    )
    fig.for_each_annotation(lambda a: a.update(text=a.text.split("=")[-1]))
    fig.update_xaxes(title=None, tickformat="%b %d", nticks=5)
    fig.update_yaxes(title=None, matches=None, showticklabels=True, rangemode="tozero")
    fig.update_layout(height=620, margin=dict(t=30))
    return fig


def growth_chart(df: pd.DataFrame):
    """분류 × 날짜 증감률. 색은 ±100%에서 자르고, 실제 값은 마우스를 올리면 보인다."""
    table = df.pivot(index="event_category", columns="date_day", values="growth_pct")
    table = table.reindex(categories_by_volume(df))
    dark = st.context.theme.type == "dark"
    middle = "#383838" if dark else "#efefef"
    fig = px.imshow(
        table,
        aspect="auto",
        zmin=-100,
        zmax=100,
        color_continuous_scale=["#e34948", middle, BAR_COLOR],
    )
    fig.update_traces(
        xgap=2,
        ygap=2,
        hovertemplate="%{y}, %{x|%b %d}: %{z:+,.1f}%<extra></extra>",
    )
    fig.update_xaxes(title=None, tickformat="%b %d", showgrid=False)
    fig.update_yaxes(title=None, dtick=1, showgrid=False)
    fig.update_coloraxes(
        colorbar=dict(
            title=None,
            tickvals=[-100, 0, 100],
            ticktext=["−100%", "0%", "+100% or more"],
        )
    )
    fig.update_layout(height=380, margin=dict(t=10))
    return fig


# ── Sidebar ───────────────────────────────────────────────────────

manifest = load_json(f"{GOLD_PREFIX}/manifest.json") or {}

with st.sidebar:
    st.title("GH Archive Analytics")
    st.divider()

    if manifest.get("data_date"):
        st.caption("Data through")
        st.write(f"{manifest['data_date']} (UTC)")
        st.caption("Last refreshed")
        st.write(manifest.get("exported_at", "—")[:19].replace("T", " ") + " UTC")
    else:
        st.caption("Last updated: —")

    st.divider()
    st.caption("S3 · Iceberg · Athena · dbt · Streamlit")

# ── Data limit note ───────────────────────────────────────────────

st.caption(
    "Counts cover events collected by GH Archive, not all GitHub activity. "
    "Google estimates it has captured about half of events, or fewer, since 2025 "
    "([source](https://opensource.googleblog.com/2026/09/how-much-should-you-trust-your-oss-data.html))."
)

# ── Tabs ──────────────────────────────────────────────────────────

(
    tab_benchmark,
    tab_insights,
    tab_trending,
    tab_activity,
    tab_labels,
    tab_pipeline,
) = st.tabs(
    [
        "Benchmark",
        "Daily Insights",
        "Trending Repos",
        "Activity Trends",
        "PR Label Usage",
        "Pipeline",
    ]
)

# ── Tab 1: Benchmark ──────────────────────────────────────────────

with tab_benchmark:
    streamlit_benchmark.render()

# ── Tab 2: Daily Insights ─────────────────────────────────────────

with tab_insights:
    st.header("Daily Insights")

    latest = load_json(f"{INSIGHT_PREFIX}/latest.json")

    if latest:
        latest_date = dt.date.fromisoformat(latest["insight_date"])
        insight_date = st.date_input(
            "Select date",
            value=latest_date,
            min_value=FIRST_INSIGHT_DATE,
            max_value=latest_date,
            width=200,
        )
        if insight_date == latest_date:
            insight = latest
        else:
            insight = load_json(
                f"{INSIGHT_PREFIX}/date={insight_date}/insight.json",
                missing_message=f"No briefing was saved for {insight_date}.",
            )
    else:
        insight = None
        st.info(
            "No insights generated yet. A new briefing is written every day at 03:30 UTC."
        )

    if insight:
        col1, col2 = st.columns([3, 1])
        with col2:
            st.metric("Data date", insight.get("insight_date", "—"))
            st.metric("Model", insight.get("model", "—"))
            generated = str(insight.get("generated_at", "—"))[:19].replace("T", " ")
            st.metric("Generated at (UTC)", generated)
        with col1:
            st.markdown(insight.get("insight_text", ""))

# ── Tab 3: Trending Repos ─────────────────────────────────────────

with tab_trending:
    st.header("Trending Repos")
    st.caption("Ranked by 7-day rolling unique contributors")

    trending_df = load_table("trending_repos")

    if trending_df.empty:
        st.info("No data available in mart_trending_repos.")
    else:
        date_options = sorted(trending_df["date_day"].unique(), reverse=True)
        selected_date = st.selectbox("Select date", options=date_options)

        repos_df = trending_df[trending_df["date_day"] == selected_date].sort_values(
            ["trending_rank", "repo_name"]
        )

        if not repos_df.empty:
            st.subheader(f"Top 20 Trending Repos — {selected_date}")
            st.plotly_chart(
                ranking_chart(
                    repos_df,
                    "repo_name",
                    "rolling_7d_contributors",
                    "7-day rolling contributors",
                ),
                width="stretch",
            )

            st.dataframe(
                repos_df[
                    [
                        "trending_rank",
                        "repo_name",
                        "rolling_7d_contributors",
                        "unique_contributors",
                        "rolling_7d_stars",
                        "rolling_7d_forks",
                    ]
                ],
                column_config={
                    "trending_rank": "Rank",
                    "repo_name": "Repository",
                    "rolling_7d_contributors": "Contributors (7d rolling)",
                    "unique_contributors": "Contributors (this day)",
                    "rolling_7d_stars": "Stars (7d)",
                    "rolling_7d_forks": "Forks (7d)",
                },
                width="stretch",
                hide_index=True,
            )
        else:
            st.info("No data available for the selected date.")

# ── Tab 4: Activity Trends ────────────────────────────────────────

with tab_activity:
    st.header("Activity Trends")

    trends_df = load_table("activity_trends")

    if trends_df.empty:
        st.info("No data available in mart_activity_trends.")
    else:
        trends_df["date_day"] = pd.to_datetime(trends_df["date_day"])
        trends_df = trends_df.sort_values("date_day")

        # 2026-12-31 raw 24시간을 세어 확인: push·create·delete는 19~23시(UTC)에만 있고, PR은 매시간 고르게 있다
        st.info(
            "**code** and **repo_activity** are not reliable trends here. GH Archive has "
            "push, create and delete events for only some hours of a day (5 of 24 on "
            "2026-12-31), so these two mostly follow gaps in the source data."
        )

        st.subheader("Daily Event Count by Category (Last 30 Days)")
        st.caption("Each chart has its own scale. Compare shapes, not heights.")
        st.plotly_chart(event_count_chart(trends_df), width="stretch")

        st.subheader("Week-over-Week Growth Rate")
        wow_df = trends_df.dropna(subset=["wow_growth_rate"])
        if not wow_df.empty:
            st.caption(
                "Compared with the same weekday one week earlier. "
                "Blue is growth, red is decline. Hover for the exact rate."
            )
            wow_df = wow_df.assign(growth_pct=wow_df["wow_growth_rate"] * 100)
            st.plotly_chart(growth_chart(wow_df), width="stretch")
        else:
            st.info("No WoW growth rate data available yet (needs 7 days of history).")

# ── Tab 5: PR Label Usage ─────────────────────────────────────────

with tab_labels:
    st.header("PR Label Usage")

    all_labels_df = load_table("label_usage")

    if all_labels_df.empty:
        st.info("No data available in mart_label_usage.")
    else:
        latest_day = all_labels_df["date_day"].max()
        labels_df = all_labels_df[all_labels_df["date_day"] == latest_day].sort_values(
            ["daily_rank", "label_name"]
        )

        st.subheader(f"Top 20 PR Labels — {latest_day}")
        st.plotly_chart(
            ranking_chart(labels_df, "label_name", "labeled_pr_count", "Labeled PRs"),
            width="stretch",
        )

        st.dataframe(
            labels_df[["daily_rank", "label_name", "labeled_pr_count", "unique_repos"]],
            column_config={
                "daily_rank": "Rank",
                "label_name": "Label",
                "labeled_pr_count": "Labeled PRs",
                "unique_repos": "Repositories",
            },
            width="stretch",
            hide_index=True,
        )

# ── Tab 6: Pipeline ───────────────────────────────────────────────


def _node(label: str, sublabel: str, color: str):
    """Render a single pipeline node."""
    st.markdown(
        f"""<div style="border:2px solid {color};border-radius:8px;padding:8px 14px;
            text-align:center;background:transparent;margin:2px 0;">
            <div style="color:{color};font-weight:700;font-size:0.85rem;">{label}</div>
            <div style="color:#888;font-size:0.76rem;margin-top:2px;">{sublabel}</div>
            </div>""",
        unsafe_allow_html=True,
    )


def _arrow(text: str = ""):
    caption = (
        f"<span style='font-size:0.72rem;color:#777;'>{text}</span><br>" if text else ""
    )
    st.markdown(
        f'<div style="text-align:center;color:#555;line-height:1;">{caption}↓</div>',
        unsafe_allow_html=True,
    )


def _section(title: str, color: str):
    st.markdown(
        f"<p style='color:{color};font-size:0.7rem;font-weight:700;letter-spacing:.08em;"
        f"text-transform:uppercase;margin-bottom:4px;'>{title}</p>",
        unsafe_allow_html=True,
    )


C_ORCH = "#2ca02c"
C_INGEST = "#1f77b4"
C_STORAGE = "#17becf"
C_DBT = "#ff7f0e"
C_AI = "#9467bd"
C_SERVE = "#d62728"

with tab_pipeline:
    st.header("Pipeline Architecture")
    st.caption(
        "End-to-end data flow — GH Archive → S3 → Iceberg (Athena + dbt) → Claude → Streamlit"
    )

    left, gap, right = st.columns([10, 1, 5])

    with left:
        _section("Ingestion — Hourly", C_INGEST)
        _node("EventBridge Scheduler", "every hour at :15 UTC", C_ORCH)
        _arrow()
        _node(
            "AWS Lambda · gh-archive-raw-ingest",
            "ingestion/lambda_function.py",
            C_INGEST,
        )
        _arrow()
        _node("GH Archive · gharchive.org", "previous hour .json.gz", C_INGEST)
        _arrow()
        _node("S3 · raw/", "year/month/day/hour partitions, never modified", C_INGEST)
        _arrow("Athena external table (partition projection)")
        _section("Transformation — Daily 03:30 UTC", C_DBT)
        _node("MWAA Serverless · gh-archive-daily", "dbt build with dbt-athena", C_ORCH)
        _arrow()
        b1, b2, b3 = st.columns(3)
        with b1:
            _node("bronze", "raw events as Iceberg", C_STORAGE)
        with b2:
            _node("silver", "parsed, deduplicated", C_STORAGE)
        with b3:
            _node("gold", "4 marts, last 90 days", C_DBT)
        _arrow()
        m1, m2, m3, m4 = st.columns(4)
        with m1:
            _node("mart_trending_repos", "7d rolling contributors", C_DBT)
        with m2:
            _node("mart_contributor_retention", "cohort retention", C_DBT)
        with m3:
            _node("mart_activity_trends", "category + WoW", C_DBT)
        with m4:
            _node("mart_label_usage", "labeled PRs", C_DBT)

    with right:
        _section("After dbt — Daily", C_AI)
        _node("VACUUM", "Iceberg snapshots kept 7 days", C_STORAGE)
        _arrow()
        _node("Claude API", "gold marts → daily briefing", C_AI)
        _arrow()
        _node("S3 · exports/", "insight + gold marts as JSON", C_STORAGE)

    st.divider()
    _section("Serving", C_SERVE)
    _node(
        "Streamlit",
        f"reads exports/ only · cache {CACHE_SECONDS // 60} min",
        C_SERVE,
    )
    st.markdown(
        "**Source:** [github.com/jiminRolandSong/gh-archive-lakehouse]"
        "(https://github.com/jiminRolandSong/gh-archive-lakehouse)"
    )

    st.divider()

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Ingestion", "Hourly", "Lambda")
    c2.metric("Gold marts", "4", "dbt-athena")
    c3.metric("Daily build", "03:30 UTC", "MWAA Serverless")
    c4.metric("AI insights", "Daily", "Claude API")
