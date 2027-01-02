"""인사이트(insights/insights_generator.py) 테스트. Athena·S3·SSM·Claude API는 가짜로 바꾼다."""

import datetime as dt
import io
import json
import urllib.error

import insights_generator as ig
import pytest


class FakeAthena:
    def __init__(self, rows, state="SUCCEEDED"):
        self.rows = rows
        self.state = state
        self.sql = []

    def start_query_execution(self, QueryString, WorkGroup):
        self.sql.append((QueryString, WorkGroup))
        return {"QueryExecutionId": "q"}

    def get_query_execution(self, QueryExecutionId):
        return {
            "QueryExecution": {
                "Status": {"State": self.state, "StateChangeReason": "boom"}
            }
        }

    def stop_query_execution(self, QueryExecutionId):
        pass

    def get_paginator(self, name):
        rows = self.rows

        class Paginator:
            def paginate(self, QueryExecutionId):
                # 첫 페이지에 머리글, 둘째 페이지에 나머지 (페이지가 나뉘어도 합쳐지는지)
                yield {"ResultSet": {"Rows": rows[:2]}}
                yield {"ResultSet": {"Rows": rows[2:]}}

        return Paginator()


def row(*values):
    return {"Data": [{} if v is None else {"VarCharValue": v} for v in values]}


def test_query_rows_maps_header_and_nulls_across_pages():
    athena = FakeAthena([row("label_name", "n"), row("bug", "3"), row("docs", None)])
    assert ig.query_rows(athena, "select 1") == [
        {"label_name": "bug", "n": "3"},
        {"label_name": "docs", "n": None},
    ]
    assert athena.sql[0][1] == "gh-archive"


def test_query_rows_raises_on_failure():
    with pytest.raises(RuntimeError, match="FAILED"):
        ig.query_rows(FakeAthena([], state="FAILED"), "select 1")


def test_queries_read_new_gold_columns():
    # v1 칸(label_applied_count, 별 기준 순위)이 아니라 바뀐 마트 칸을 읽는다 (ADR-016, 021)
    assert "labeled_pr_count" in ig.QUERIES["label_usage"]
    assert "label_applied_count" not in ig.QUERIES["label_usage"]
    assert "rolling_7d_contributors" in ig.QUERIES["trending_repos"]
    assert "mart_activity_trends" in ig.QUERIES["activity_trends"]
    assert all("gh_archive_gold." in sql for sql in ig.QUERIES.values())


SAMPLE = {
    "trending_repos": [
        {"repo_name": "a/b", "date_day": "2026-11-28", "trending_rank": "1"},
        {"repo_name": "c/d", "date_day": "2026-11-28", "trending_rank": "2"},
    ],
    "activity_trends": [{"date_day": "2026-11-28", "event_category": "star"}],
    "label_usage": [{"label_name": "bug", "labeled_pr_count": "12"}],
}


def test_data_date_is_latest_mart_day():
    assert ig.data_date(SAMPLE) == "2026-11-28"
    only_activity = {
        "trending_repos": [],
        "activity_trends": [{"date_day": "2026-11-27"}],
    }
    assert ig.data_date(only_activity) == "2026-11-27"
    with pytest.raises(RuntimeError):
        ig.data_date({"trending_repos": [], "activity_trends": []})


def test_prompt_contains_data_and_date():
    prompt = ig.build_prompt(SAMPLE)
    assert "2026-11-28" in prompt
    assert '"a/b"' in prompt and '"bug"' in prompt
    assert "7-day rolling unique contributors" in prompt
    # 원본에 push·create·delete가 일부 시간에만 있어서, 그 증감을 활동 변화로 쓰지 않게 한다
    assert "mostly reflect source gaps" in prompt


class FakeSsm:
    def __init__(self):
        self.calls = []

    def get_parameter(self, Name, WithDecryption):
        self.calls.append((Name, WithDecryption))
        return {"Parameter": {"Value": "from-ssm"}}


def test_api_key_prefers_environment_then_ssm():
    ssm = FakeSsm()
    assert ig.api_key(ssm, environ={"ANTHROPIC_API_KEY": "from-env"}) == "from-env"
    assert ssm.calls == []
    assert ig.api_key(ssm, environ={}) == "from-ssm"
    assert ssm.calls == [("/gh-archive/anthropic-api-key", True)]


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def test_call_claude_sends_headers_and_joins_text(monkeypatch):
    seen = {}

    def fake_urlopen(request, timeout):
        seen["headers"] = {k.lower(): v for k, v in request.header_items()}
        seen["body"] = json.loads(request.data)
        payload = {
            "model": "claude-sonnet-5-5",
            "content": [
                {"type": "text", "text": "Hello "},
                {"type": "text", "text": "world"},
            ],
            "usage": {"input_tokens": 10, "output_tokens": 2},
        }
        return FakeResponse(json.dumps(payload).encode())

    monkeypatch.setattr(ig.urllib.request, "urlopen", fake_urlopen)
    result = ig.call_claude("k", "claude-sonnet-5-5", "prompt")
    assert result["text"] == "Hello world"
    assert result["usage"]["output_tokens"] == 2
    assert seen["headers"]["x-api-key"] == "k"
    assert seen["headers"]["anthropic-version"] == "2023-06-01"
    assert seen["body"]["model"] == "claude-sonnet-5-5"
    assert seen["body"]["messages"][0]["content"] == "prompt"


def test_call_claude_reports_http_errors(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(
            request.full_url,
            404,
            "Not Found",
            {},
            io.BytesIO(b'{"error":"model not found"}'),
        )

    monkeypatch.setattr(ig.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match="HTTP 404.*model not found"):
        ig.call_claude("k", "bad-model", "prompt")


def test_call_claude_fails_without_text(monkeypatch):
    def fake_urlopen(request, timeout):
        return FakeResponse(
            json.dumps(
                {
                    "content": [{"type": "thinking", "thinking": "..."}],
                    "stop_reason": "max_tokens",
                    "usage": {"output_tokens": 4096},
                }
            ).encode()
        )

    monkeypatch.setattr(ig.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(
        RuntimeError, match=r"no text.*block_types=\['thinking'\].*output_tokens"
    ):
        ig.call_claude("k", "m", "prompt")


def test_call_claude_fails_when_text_is_cut_off(monkeypatch):
    # 글이 일부 있어도 길이 제한에서 끊겼으면 저장하지 않게 실패시킨다
    def fake_urlopen(request, timeout):
        return FakeResponse(
            json.dumps(
                {
                    "content": [{"type": "text", "text": "Top repos are"}],
                    "stop_reason": "max_tokens",
                    "usage": {"output_tokens": 4096},
                }
            ).encode()
        )

    monkeypatch.setattr(ig.urllib.request, "urlopen", fake_urlopen)
    with pytest.raises(RuntimeError, match=r"cut off.*max_tokens.*output_tokens"):
        ig.call_claude("k", "m", "prompt")


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, Bucket, Key, Body, ContentType):
        self.objects[(Bucket, Key)] = Body


def test_save_writes_dated_file_and_latest():
    result = {"text": "insight", "model": "m", "usage": {}}
    record = ig.build_record(
        "2026-11-28",
        SAMPLE,
        result,
        now=dt.datetime(2026, 11, 29, 3, 40, tzinfo=dt.UTC),
    )
    s3 = FakeS3()
    keys = ig.save_insight(s3, "lake", record)
    assert keys == [
        "exports/insights/date=2026-11-28/insight.json",
        "exports/insights/latest.json",
    ]
    saved = json.loads(s3.objects[("lake", keys[0])])
    assert saved["insight_date"] == "2026-11-28"
    assert saved["insight_text"] == "insight"
    assert saved["generated_at"] == "2026-11-29T03:40:00+00:00"
    assert s3.objects[("lake", keys[0])] == s3.objects[("lake", keys[1])]
