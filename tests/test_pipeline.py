"""매일 작업(orchestration/mwaa/pipeline.py)의 날짜 계산과 Athena 정리 단계 테스트.

날짜가 틀리면 엉뚱한 날을 지우고 다시 쓴다. 접속 없이 판정 부분만 본다.
"""

import datetime as dt
import json
from types import SimpleNamespace

import pipeline
import pytest


def utc(*args):
    return dt.datetime(*args, tzinfo=dt.UTC)


def test_scheduled_run_processes_previous_day():
    run = SimpleNamespace(conf={}, run_after=utc(2026, 11, 29, 3, 30))
    assert pipeline.run_days({"dag_run": run}, environ={}) == (
        dt.date(2026, 11, 28),
        dt.date(2026, 11, 28),
    )


def test_retry_keeps_the_same_day_even_after_midnight():
    # 재시도는 같은 실행(run_after 그대로)이라 날짜가 바뀌지 않는다.
    run = SimpleNamespace(conf={}, run_after=utc(2026, 11, 29, 23, 58))
    assert pipeline.run_days({"dag_run": run}, environ={})[0] == dt.date(2026, 11, 28)


def test_falls_back_to_logical_date_then_now():
    context = {"dag_run": None, "logical_date": utc(2026, 7, 23, 3, 30)}
    assert pipeline.run_days(context, environ={})[0] == dt.date(2026, 7, 22)
    start, end = pipeline.run_days({}, environ={})
    assert start == end == (dt.datetime.now(dt.UTC) - dt.timedelta(days=1)).date()


def test_override_parameters_from_environment():
    run = SimpleNamespace(conf={}, run_after=utc(2026, 11, 29, 3, 30))
    environ = {"START_DAY": "2026-11-20", "END_DAY": "2026-11-22"}
    assert pipeline.run_days({"dag_run": run}, environ=environ) == (
        dt.date(2026, 11, 20),
        dt.date(2026, 11, 22),
    )
    # END_DAY가 없으면 하루
    assert pipeline.run_days({}, environ={"START_DAY": "2026-11-20"}) == (
        dt.date(2026, 11, 20),
        dt.date(2026, 11, 20),
    )


def test_override_from_airflow_params():
    context = {"params": {"START_DAY": "2026-11-20", "END_DAY": "2026-11-21"}}
    assert pipeline.run_days(context, environ={}) == (
        dt.date(2026, 11, 20),
        dt.date(2026, 11, 21),
    )


def test_empty_params_mean_previous_day():
    # daily.yaml의 기본값은 빈 문자열이다
    run = SimpleNamespace(conf={}, run_after=utc(2026, 11, 29, 3, 30))
    context = {"dag_run": run, "params": {"START_DAY": "", "END_DAY": ""}}
    assert pipeline.run_days(context, environ={})[0] == dt.date(2026, 11, 28)


def test_override_from_run_conf_wins():
    run = SimpleNamespace(conf={"START_DAY": "2026-11-01"}, run_after=None)
    assert pipeline.run_days({"dag_run": run}, environ={"START_DAY": "2026-11-09"})[
        0
    ] == dt.date(2026, 11, 1)


@pytest.mark.parametrize(
    "environ",
    [
        {"START_DAY": "2026-11-22", "END_DAY": "2026-11-20"},  # 거꾸로
        {"START_DAY": "2026-07-01", "END_DAY": "2026-08-15"},  # 1시간 안에 안 끝남
        {"START_DAY": "2026/11/20"},  # 형식
    ],
)
def test_bad_ranges_fail_before_touching_tables(environ):
    with pytest.raises(ValueError):
        pipeline.run_days({}, environ=environ)


def test_dbt_command_passes_explicit_days():
    cmd = pipeline.dbt_command(
        "/work/dbt_project", dt.date(2026, 11, 28), dt.date(2026, 11, 28)
    )
    assert cmd[3:6] == ["build", "--project-dir", "/work/dbt_project"]
    assert json.loads(cmd[cmd.index("--vars") + 1]) == {
        "start_day": "2026-11-28",
        "end_day": "2026-11-28",
    }


def test_lake_bucket_is_required():
    assert pipeline.lake_bucket({"LAKE_BUCKET": "b"}) == "b"
    with pytest.raises(RuntimeError):
        pipeline.lake_bucket({})


def test_maintenance_sets_7_day_retention_before_vacuum():
    alter, vacuum = pipeline.maintenance_statements("gh_archive_silver.silver_events")
    assert "'vacuum_max_snapshot_age_seconds'='604800'" in alter
    assert alter.startswith("alter table gh_archive_silver.silver_events")
    assert vacuum == "vacuum gh_archive_silver.silver_events"


def test_only_day_partitioned_tables_are_vacuumed():
    # gold 마트는 매일 새로 만들어 스냅샷이 쌓이지 않는다.
    assert all("gold" not in table for table in pipeline.INCREMENTAL_TABLES)
    assert len(pipeline.INCREMENTAL_TABLES) == 3


class FakeAthena:
    def __init__(self, states, reason=""):
        self.states = list(states)
        self.reason = reason
        self.started = []
        self.stopped = []

    def start_query_execution(self, QueryString, WorkGroup):
        self.started.append((QueryString, WorkGroup))
        return {"QueryExecutionId": "q1"}

    def get_query_execution(self, QueryExecutionId):
        state = self.states.pop(0) if len(self.states) > 1 else self.states[0]
        return {
            "QueryExecution": {
                "Status": {"State": state, "StateChangeReason": self.reason},
                "Statistics": {
                    "TotalExecutionTimeInMillis": 1500,
                    "DataScannedInBytes": 0,
                },
            }
        }

    def stop_query_execution(self, QueryExecutionId):
        self.stopped.append(QueryExecutionId)


def test_run_athena_waits_for_success():
    athena = FakeAthena(["QUEUED", "RUNNING", "SUCCEEDED"])
    result = pipeline.run_athena(athena, "vacuum t", poll_seconds=0)
    assert result["seconds"] == 1.5
    assert athena.started == [("vacuum t", "gh-archive")]


def test_run_athena_raises_on_failure():
    athena = FakeAthena(["FAILED"], reason="ICEBERG_VACUUM_MORE_RUNS_NEEDED")
    with pytest.raises(RuntimeError, match="ICEBERG_VACUUM_MORE_RUNS_NEEDED"):
        pipeline.run_athena(athena, "vacuum t", poll_seconds=0)


def test_run_athena_stops_query_on_timeout():
    athena = FakeAthena(["RUNNING"])
    with pytest.raises(TimeoutError):
        pipeline.run_athena(athena, "vacuum t", poll_seconds=0, timeout=-1)
    assert athena.stopped == ["q1"]


def test_export_keeps_text_columns_as_text():
    rows = [
        {
            "date_day": "2026-11-28",
            "label_name": "2024",  # 숫자처럼 보이는 라벨 이름
            "labeled_pr_count": "12",
            "wow_growth_rate": "0.25",
            "unique_repos": None,
        }
    ]
    assert pipeline.typed_rows(rows) == [
        {
            "date_day": "2026-11-28",
            "label_name": "2024",
            "labeled_pr_count": 12,
            "wow_growth_rate": 0.25,
            "unique_repos": None,
        }
    ]


def test_export_queries_cover_what_streamlit_reads():
    assert set(pipeline.GOLD_EXPORTS) == {
        "trending_repos",
        "activity_trends",
        "label_usage",
    }
    assert "rolling_7d_contributors" in pipeline.GOLD_EXPORTS["trending_repos"]
    assert "labeled_pr_count" in pipeline.GOLD_EXPORTS["label_usage"]
    # 파일 이름(activity_trends.json)과 마트 이름이 같다 (ADR-034)
    assert "mart_activity_trends" in pipeline.GOLD_EXPORTS["activity_trends"]
    assert all("gh_archive_gold." in sql for sql in pipeline.GOLD_EXPORTS.values())


def test_manifest_records_data_date_and_counts():
    tables = {
        "trending_repos": [{"date_day": "2026-11-27"}, {"date_day": "2026-11-28"}],
        "label_usage": [],
    }
    manifest = pipeline.gold_manifest(tables, now=utc(2026, 11, 29, 3, 40))
    assert manifest == {
        "exported_at": "2026-11-29T03:40:00+00:00",
        "data_date": "2026-11-28",
        "rows": {"trending_repos": 2, "label_usage": 0},
    }
    assert pipeline.gold_manifest({"trending_repos": []})["data_date"] is None
