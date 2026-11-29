"""PostgreSQL 실행기·적재 스크립트의 계산 부분 테스트 (DB 없음).

설정 확인이 틀리면 ADR-028과 다른 설정으로 잰 결과가 정식 결과로 남는다.
스키마 이름 검사는 식별자에 엉뚱한 글자가 들어가는 것을 막는다.
"""

import pytest
from pg_load import index_name, schema_name
from postgres_engine import (
    QUERIES,
    QUERY_DIR,
    official_problems,
    query_cost_usd,
    settings_problems,
)

EXPECTED = {"shared_buffers": "4GB", "work_mem": "256MB"}


def test_settings_match():
    assert (
        settings_problems({"shared_buffers": "4GB", "work_mem": "256MB"}, EXPECTED)
        == []
    )


def test_settings_mismatch_is_reported():
    problems = settings_problems(
        {"shared_buffers": "128MB", "work_mem": "256MB"}, EXPECTED
    )
    assert problems == ["shared_buffers = 128MB (기대 4GB)"]


def test_missing_setting_is_reported():
    assert len(settings_problems({}, EXPECTED)) == 2


def test_schema_name():
    assert schema_name("silver_day", "m", "index") == "silver_day_m_index"


@pytest.mark.parametrize(
    ("layout", "scale", "pg_layout"),
    [
        ("silver_day", "m", "btree"),
        ("silver day", "m", "heap"),
        ("silver_day", "M;", "heap"),
    ],
)
def test_schema_name_rejects_bad_parts(layout, scale, pg_layout):
    with pytest.raises(ValueError):
        schema_name(layout, scale, pg_layout)


def test_index_name_from_sql():
    sql = "create index silver_events_brin_created_at on silver_events using brin (created_at)"
    assert index_name(sql) == "silver_events_brin_created_at"


def test_cost_is_seconds_times_hourly_rate():
    assert query_cost_usd(3600, 0.2016) == pytest.approx(0.2016)


def test_official_allowed_only_on_clean_ec2():
    assert official_problems("Linux", "m7i.xlarge", "m7i.xlarge", False) == []
    assert official_problems("Windows", None, "m7i.xlarge", False) != []


def test_postgres_queries_match_duckdb_query_names():
    duckdb_dir = QUERY_DIR.parent / "duckdb"
    assert sorted(p.stem for p in QUERY_DIR.glob("*.sql")) == sorted(QUERIES)
    assert sorted(p.name for p in QUERY_DIR.glob("*.sql")) == sorted(
        p.name for p in duckdb_dir.glob("*.sql")
    )
