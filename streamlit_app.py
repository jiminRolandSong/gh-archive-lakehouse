"""GH Archive 대시보드 (Streamlit). 매일 작업이 S3에 내보낸 파일만 읽는다 (ADR-026).

v1은 Snowflake 마트를 직접 조회했다. 지금은 매일 작업(MWAA Serverless)이
- s3://<lake>/exports/gold/{trending_repos,activity_trends,label_usage,manifest}.json
- s3://<lake>/exports/insights/latest.json
을 쓰고, 이 앱은 그 파일을 읽어 그린다. 쿼리 엔진·DB 연결이 없다.

자격 증명 (읽기 전용 IAM 사용자 gh-archive-streamlit, exports/ 읽기만):
- Streamlit Community Cloud: 앱 Settings → Secrets 에 [aws] access_key_id, secret_access_key, bucket
- 노트북: AWS CLI 기본 자격 증명 + 환경 변수 LAKE_BUCKET
"""

import json
import os

import boto3
import pandas as pd
import plotly.express as px
import streamlit as st

REGION = "us-east-1"
GOLD_PREFIX = "exports/gold"
INSIGHT_KEY = "exports/insights/latest.json"
CACHE_SECONDS = 600  # 매일 한 번 바뀌는 파일이라 10분이면 충분하다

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


def load_json(key: str):
    name = bucket()
    if not name:
        st.error(
            "Bucket is not configured (Streamlit secret aws.bucket or LAKE_BUCKET)."
        )
        return None
    try:
        return read_json(name, key)
    except Exception as e:  # noqa: BLE001 — 화면에 원인을 보여 주고 나머지 탭은 계속 그린다
        st.error(f"Could not read {key}: {type(e).__name__}")
        return None


def load_table(name: str) -> pd.DataFrame:
    rows = load_json(f"{GOLD_PREFIX}/{name}.json")
    return pd.DataFrame(rows or [])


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

# ── Tabs ──────────────────────────────────────────────────────────

tab_insights, tab_trending, tab_activity, tab_labels, tab_pipeline = st.tabs(
    [
        "Daily Insights",
        "Trending Repos",
        "Activity Trends",
        "PR Label Usage",
        "Pipeline",
    ]
)

# ── Tab 1: Daily Insights ─────────────────────────────────────────

with tab_insights:
    st.header("Daily Insights")

    insight = load_json(INSIGHT_KEY)

    if insight:
        col1, col2 = st.columns([3, 1])
        with col2:
            st.metric("Data date", insight.get("insight_date", "—"))
            st.metric("Model", insight.get("model", "—"))
            generated = str(insight.get("generated_at", "—"))[:19].replace("T", " ")
            st.metric("Generated at (UTC)", generated)
        with col1:
            st.markdown(insight.get("insight_text", ""))
    else:
        st.info(
            "No insights generated yet. A new briefing is written every day at 03:30 UTC."
        )

# ── Tab 2: Trending Repos ─────────────────────────────────────────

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
                width="stretch",
                hide_index=True,
            )

            fig = px.bar(
                repos_df,
                x="repo_name",
                y="rolling_7d_contributors",
                color="rolling_7d_contributors",
                color_continuous_scale="Blues",
                labels={
                    "repo_name": "Repository",
                    "rolling_7d_contributors": "7-Day Rolling Contributors",
                },
                title=f"Top 20 Trending Repos — {selected_date}",
            )
            fig.update_layout(
                coloraxis_showscale=False,
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
            )
            fig.update_xaxes(showticklabels=False)
            st.plotly_chart(fig, width="stretch")
        else:
            st.info("No data available for the selected date.")

# ── Tab 3: Activity Trends ────────────────────────────────────────

with tab_activity:
    st.header("Activity Trends")

    trends_df = load_table("activity_trends")

    if trends_df.empty:
        st.info("No data available in mart_activity_trends.")
    else:
        trends_df["date_day"] = pd.to_datetime(trends_df["date_day"]).dt.date
        trends_df = trends_df.sort_values(
            ["date_day", "event_count"], ascending=[True, False]
        )

        fig_count = px.line(
            trends_df,
            x="date_day",
            y="event_count",
            color="event_category",
            markers=True,
            labels={
                "date_day": "Date",
                "event_count": "Event Count",
                "event_category": "Category",
            },
            title="Daily Event Count by Category (Last 30 Days)",
            color_discrete_sequence=px.colors.qualitative.Set2,
        )
        fig_count.update_layout(
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            legend=dict(orientation="h", yanchor="bottom", y=1.02),
        )
        st.plotly_chart(fig_count, width="stretch")

        st.subheader("Week-over-Week Growth Rate")
        wow_df = trends_df.dropna(subset=["wow_growth_rate"])
        if not wow_df.empty:
            fig_wow = px.line(
                wow_df,
                x="date_day",
                y="wow_growth_rate",
                color="event_category",
                markers=True,
                labels={
                    "date_day": "Date",
                    "wow_growth_rate": "WoW Growth Rate",
                    "event_category": "Category",
                },
                title="Week-over-Week Growth Rate by Category",
                color_discrete_sequence=px.colors.qualitative.Set2,
            )
            fig_wow.add_hline(y=0, line_dash="dash", line_color="gray", opacity=0.5)
            fig_wow.update_layout(
                plot_bgcolor="rgba(0,0,0,0)",
                paper_bgcolor="rgba(0,0,0,0)",
                legend=dict(orientation="h", yanchor="bottom", y=1.02),
            )
            st.plotly_chart(fig_wow, width="stretch")
        else:
            st.info("No WoW growth rate data available yet (needs 7 days of history).")

# ── Tab 4: PR Label Usage ─────────────────────────────────────────

with tab_labels:
    st.header("PR Label Usage")

    all_labels_df = load_table("label_usage")

    if all_labels_df.empty:
        st.info("No data available in mart_label_usage.")
    else:
        latest_day = all_labels_df["date_day"].max()
        labels_df = all_labels_df[all_labels_df["date_day"] == latest_day].sort_values(
            "labeled_pr_count", ascending=True
        )

        fig = px.bar(
            labels_df,
            x="labeled_pr_count",
            y="label_name",
            orientation="h",
            color="labeled_pr_count",
            color_continuous_scale="Teal",
            text="labeled_pr_count",
            labels={"labeled_pr_count": "Labeled PRs", "label_name": "Label"},
            title=f"Top 20 PR Labels — {latest_day}",
        )
        fig.update_traces(textposition="outside")
        fig.update_layout(
            coloraxis_showscale=False,
            plot_bgcolor="rgba(0,0,0,0)",
            paper_bgcolor="rgba(0,0,0,0)",
            yaxis=dict(automargin=True),
        )
        st.plotly_chart(fig, width="stretch")

        st.dataframe(
            labels_df.sort_values("daily_rank")[
                ["daily_rank", "label_name", "labeled_pr_count", "unique_repos"]
            ],
            width="stretch",
            hide_index=True,
        )

# ── Tab 5: Pipeline ───────────────────────────────────────────────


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
