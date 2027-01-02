"""매일 인사이트: gold 마트 → Claude API → S3 JSON (ADR-025).

매일 작업(orchestration/mwaa/pipeline.py의 generate_insights)이 부른다. 노트북에서 직접 돌릴 수도 있다:
    $env:LAKE_BUCKET = terraform "-chdir=infra/terraform/main" output -raw lake_bucket
    .venv\\Scripts\\python insights/insights_generator.py

v1은 Snowflake 마트를 읽고 Snowflake 테이블에 저장했다. 바뀐 것:
- 읽기: Athena gh_archive_gold (workgroup gh-archive). 트렌딩 순위 기준은 rolling_7d_contributors (ADR-021),
  라벨은 labeled_pr_count (ADR-016).
- 저장: s3://<lake>/exports/insights/date=YYYY-MM-DD/insight.json 과 exports/insights/latest.json.
  날짜는 실행 날짜가 아니라 마트의 최신 데이터 날짜다. 같은 날을 다시 돌리면 덮어쓴다 (멱등).
- API 키: 환경 변수 ANTHROPIC_API_KEY가 있으면 그것(노트북), 없으면 SSM SecureString.
- Claude API는 anthropic 패키지 없이 HTTPS로 부른다 (워커에 사전 설치되어 있지 않아 zip이 커지지 않게).
"""

import datetime as dt
import json
import os
import time
import urllib.error
import urllib.request

REGION = os.environ.get("AWS_REGION", "us-east-1")
WORKGROUP = "gh-archive"
GOLD = "gh_archive_gold"
DEFAULT_MODEL = "claude-sonnet-5-5"
API_KEY_PARAMETER = "/gh-archive/anthropic-api-key"
API_URL = "https://api.anthropic.com/v1/messages"
API_VERSION = "2023-06-01"
# 2026-12-06 예약 실행이 1024에서 글 없이 끝났다 (stop_reason=max_tokens). 인사이트 글보다 넉넉하게 둔다.
MAX_TOKENS = 4096
EXPORT_PREFIX = "exports/insights"

QUERIES = {
    # 최신 날짜 Top 10 (순위 = 7행 이동 고유 기여자 합)
    "trending_repos": f"""
        select repo_name, date_day, trending_rank, rolling_7d_contributors,
               unique_contributors, rolling_7d_stars, rolling_7d_forks
        from {GOLD}.mart_trending_repos
        where date_day = (select max(date_day) from {GOLD}.mart_trending_repos)
          and trending_rank <= 10
        order by trending_rank, repo_name
    """,
    # 최신 날짜 포함 7일
    "activity_trends": f"""
        select date_day, event_category, event_count, wow_growth_rate
        from {GOLD}.mart_activity_trends
        where date_day > (select max(date_day) from {GOLD}.mart_activity_trends) - interval '7' day
        order by date_day desc, event_count desc
    """,
    # 최신 날짜 Top 10
    "label_usage": f"""
        select label_name, labeled_pr_count, unique_repos, daily_rank
        from {GOLD}.mart_label_usage
        where date_day = (select max(date_day) from {GOLD}.mart_label_usage)
          and daily_rank <= 10
        order by daily_rank, label_name
    """,
}


# ---------- Athena ----------


def query_rows(
    athena, sql: str, poll_seconds: float = 1.0, timeout: int = 300
) -> list[dict]:
    """쿼리 결과를 dict 목록으로. 값은 문자열(Athena 결과 그대로), null은 None."""
    query_id = athena.start_query_execution(QueryString=sql, WorkGroup=WORKGROUP)[
        "QueryExecutionId"
    ]
    deadline = time.time() + timeout
    while True:
        status = athena.get_query_execution(QueryExecutionId=query_id)[
            "QueryExecution"
        ]["Status"]
        if status["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        if time.time() > deadline:
            athena.stop_query_execution(QueryExecutionId=query_id)
            raise TimeoutError(f"athena query timed out: {sql}")
        time.sleep(poll_seconds)
    if status["State"] != "SUCCEEDED":
        raise RuntimeError(
            f"athena {status['State']}: {status.get('StateChangeReason')}"
        )

    rows: list[list] = []
    paginator = athena.get_paginator("get_query_results")
    for page in paginator.paginate(QueryExecutionId=query_id):
        for row in page["ResultSet"]["Rows"]:
            rows.append([cell.get("VarCharValue") for cell in row["Data"]])
    if not rows:
        return []
    header, body = rows[0], rows[1:]
    return [dict(zip(header, values, strict=True)) for values in body]


def fetch_mart_data(athena) -> dict:
    return {name: query_rows(athena, sql) for name, sql in QUERIES.items()}


def data_date(data: dict) -> str:
    """인사이트가 다루는 날짜 = 트렌딩 마트의 최신 날짜 (없으면 활동 추이의 최신 날짜)."""
    for name in ("trending_repos", "activity_trends"):
        days = [row["date_day"] for row in data.get(name, []) if row.get("date_day")]
        if days:
            return max(days)
    raise RuntimeError("gold marts are empty: nothing to summarize")


# ---------- 프롬프트 ----------


def build_prompt(data: dict) -> str:
    def block(rows):
        return json.dumps(rows, indent=2, ensure_ascii=False)

    return f"""You are a developer trends analyst. Below is GitHub activity data for {data_date(data)} (UTC)
from a daily dbt pipeline on GH Archive data (S3 + Iceberg, queried with Athena).

## Trending Repositories (Top 10, ranked by 7-day rolling unique contributors)
{block(data["trending_repos"])}

## Activity by Event Category (last 7 days; wow_growth_rate compares with 7 rows earlier, null if not enough history)
{block(data["activity_trends"])}

## Most Used PR Labels (Top 10 by number of labeled pull requests)
{block(data["label_usage"])}

Write a concise developer trends briefing (max 300 words) covering:
1. Which repositories are gaining the most momentum and why they might be trending
2. Notable shifts in developer activity patterns across event categories
3. What the PR label patterns reveal about developer workflows

Be specific and reference actual repo names and numbers from the data.
Use only the numbers above. If a category is missing or a growth rate is null, say so briefly instead of guessing.
Push, create and delete events are present in the source for only some hours of a day, so changes in "code" and "repo_activity" mostly reflect source gaps. Do not present them as shifts in developer activity.
Write in a confident, analyst tone suitable for a daily engineering newsletter.
"""


# ---------- Claude API ----------


def api_key(ssm=None, environ: dict | None = None) -> str:
    environ = os.environ if environ is None else environ
    if environ.get("ANTHROPIC_API_KEY"):
        return environ["ANTHROPIC_API_KEY"]
    if ssm is None:
        import boto3

        ssm = boto3.client("ssm", region_name=REGION)
    name = environ.get("ANTHROPIC_API_KEY_PARAMETER", API_KEY_PARAMETER)
    return ssm.get_parameter(Name=name, WithDecryption=True)["Parameter"]["Value"]


def call_claude(key: str, model: str, prompt: str, timeout: int = 120) -> dict:
    """Messages API 한 번. 반환: text, model, usage."""
    body = json.dumps(
        {
            "model": model,
            "max_tokens": MAX_TOKENS,
            "messages": [{"role": "user", "content": prompt}],
        }
    ).encode()
    request = urllib.request.Request(
        API_URL,
        data=body,
        method="POST",
        headers={
            "x-api-key": key,
            "anthropic-version": API_VERSION,
            "content-type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = json.loads(response.read())
    except urllib.error.HTTPError as error:
        # 응답 본문에는 키가 들어 있지 않다. 원인(모델 이름, 한도 등)을 보려고 앞부분만 남긴다.
        detail = error.read()[:500].decode(errors="replace")
        raise RuntimeError(f"Claude API HTTP {error.code}: {detail}") from None
    text = "".join(
        block.get("text", "")
        for block in payload.get("content", [])
        if block.get("type") == "text"
    ).strip()
    if not text:
        # 다음에 같은 일이 생기면 무엇이 토큰을 썼는지 보이게 블록 종류와 사용량을 남긴다 (본문은 남기지 않음).
        block_types = [block.get("type") for block in payload.get("content", [])]
        raise RuntimeError(
            f"Claude API returned no text: stop_reason={payload.get('stop_reason')}"
            f" block_types={block_types} usage={payload.get('usage', {})}"
        )
    if payload.get("stop_reason") == "max_tokens":
        # 길이 제한에서 끊긴 글은 저장하지 않는다. 작업이 실패하고 latest.json은 직전 글로 남는다.
        raise RuntimeError(
            f"Claude API text was cut off: stop_reason=max_tokens"
            f" max_tokens={MAX_TOKENS} usage={payload.get('usage', {})}"
        )
    return {
        "text": text,
        "model": payload.get("model", model),
        "usage": payload.get("usage", {}),
    }


# ---------- 저장 ----------


def export_keys(day: str) -> list[str]:
    return [f"{EXPORT_PREFIX}/date={day}/insight.json", f"{EXPORT_PREFIX}/latest.json"]


def build_record(
    day: str, data: dict, result: dict, now: dt.datetime | None = None
) -> dict:
    now = now or dt.datetime.now(dt.UTC)
    return {
        "insight_date": day,
        "generated_at": now.isoformat(timespec="seconds"),
        "model": result["model"],
        "usage": result["usage"],
        "insight_text": result["text"],
        "data": data,
    }


def save_insight(s3, bucket: str, record: dict) -> list[str]:
    body = json.dumps(record, ensure_ascii=False, indent=2).encode()
    keys = export_keys(record["insight_date"])
    for key in keys:
        s3.put_object(
            Bucket=bucket,
            Key=key,
            Body=body,
            ContentType="application/json; charset=utf-8",
        )
    return keys


# ---------- 실행 ----------


def run(bucket: str, model: str | None = None) -> dict:
    import boto3

    model = model or os.environ.get("CLAUDE_MODEL") or DEFAULT_MODEL
    athena = boto3.client("athena", region_name=REGION)
    data = fetch_mart_data(athena)
    day = data_date(data)
    print(
        f"INSIGHT_DATA date={day} trending={len(data['trending_repos'])} "
        f"activity={len(data['activity_trends'])} labels={len(data['label_usage'])}",
        flush=True,
    )
    result = call_claude(api_key(), model, build_prompt(data))
    print("INSIGHT_TEXT\n" + result["text"], flush=True)
    record = build_record(day, data, result)
    keys = save_insight(boto3.client("s3", region_name=REGION), bucket, record)
    summary = {
        "insight_date": day,
        "model": result["model"],
        "usage": result["usage"],
        "chars": len(result["text"]),
        "keys": keys,
    }
    print("INSIGHT_RESULT " + json.dumps(summary), flush=True)
    return summary


if __name__ == "__main__":
    run(os.environ["LAKE_BUCKET"])
