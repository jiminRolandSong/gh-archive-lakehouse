"""Daily Insights 탭의 날짜 선택 (ADR-037). 앱을 화면 없이 실행하고 S3 읽기만 가짜로 바꾼다.

streamlit은 앱 의존성(requirements.txt)이라 CI의 python 작업에는 없다. 없으면 건너뛴다.
"""

import datetime as dt
import io
import json
from pathlib import Path

import pytest

pytest.importorskip("streamlit")

import boto3  # noqa: E402
import streamlit as st  # noqa: E402
from botocore.exceptions import ClientError  # noqa: E402
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = Path(__file__).parents[1] / "streamlit_app.py"


def insight(day: str) -> dict:
    return {"insight_date": day, "insight_text": f"briefing {day}", "model": "m"}


FILES = {
    "exports/insights/latest.json": insight("2026-12-29"),
    "exports/insights/date=2026-12-10/insight.json": insight("2026-12-10"),
}


class FakeS3:
    def __init__(self, error_code: str):
        self.error_code = error_code

    def get_object(self, Bucket, Key):
        if Key in FILES:
            return {"Body": io.BytesIO(json.dumps(FILES[Key]).encode())}
        raise ClientError({"Error": {"Code": self.error_code}}, "GetObject")


@pytest.fixture
def run_app(monkeypatch):
    def run(error_code: str = "AccessDenied") -> AppTest:
        st.cache_data.clear()
        st.cache_resource.clear()
        monkeypatch.setenv("LAKE_BUCKET", "lake")
        monkeypatch.setattr(boto3, "client", lambda *a, **k: FakeS3(error_code))
        app = AppTest.from_file(str(APP), default_timeout=60).run()
        assert not app.exception
        return app

    return run


def briefings(app: AppTest) -> list[str]:
    return [m.value for m in app.markdown if m.value.startswith("briefing")]


def pick(app: AppTest, day: dt.date) -> AppTest:
    app.date_input[0].set_value(day).run()
    assert not app.exception
    return app


def test_opens_on_latest(run_app):
    app = run_app()
    assert app.date_input[0].value == dt.date(2026, 12, 29)
    assert app.date_input[0].min == dt.date(2026, 12, 5)
    assert briefings(app) == ["briefing 2026-12-29"]


def test_shows_past_date(run_app):
    app = pick(run_app(), dt.date(2026, 12, 10))
    assert briefings(app) == ["briefing 2026-12-10"]


def test_missing_date_is_a_note_not_an_error(run_app):
    app = pick(run_app(), dt.date(2026, 12, 11))
    assert briefings(app) == []
    assert "No briefing was saved for 2026-12-11." in [i.value for i in app.info]
    assert not [e for e in app.error if "insights" in e.value]


def test_other_failure_is_still_an_error(run_app):
    app = pick(run_app("SlowDown"), dt.date(2026, 12, 11))
    assert [e for e in app.error if "date=2026-12-11" in e.value]
