"""DuckDB 실행기의 계산 부분 테스트 (DuckDB·데이터 없음).

정식 측정 조건 검사가 틀리면 노트북 시간이 bench/results/에 섞이고(CLAUDE.md §5-14),
비용 계산이 틀리면 비용 표가 조용히 어긋난다.
"""

import pytest
from common import LAYOUTS, query_path
from duckdb_engine import (
    current_snapshot_id,
    iceberg_version,
    query_cost_usd,
)


def test_iceberg_version_strips_suffix():
    assert iceberg_version("00001-abc.metadata.json") == "00001-abc"


def test_iceberg_version_rejects_other_files():
    with pytest.raises(ValueError):
        iceberg_version("snap-1.avro")


def test_current_snapshot_id():
    assert current_snapshot_id({"current-snapshot-id": 42, "snapshots": []}) == 42


def test_cost_is_seconds_times_hourly_rate():
    assert query_cost_usd(3600, 0.2016) == pytest.approx(0.2016)
    assert query_cost_usd(1.8, 0.2016) == pytest.approx(0.0001008)


def test_every_layout_query_has_a_duckdb_sql_file():
    # 레이아웃마다 재는 쿼리(common.LAYOUTS)의 SQL이 쿼리 세트 폴더에 있어야 한다 (ADR-031)
    for layout, spec in LAYOUTS.items():
        for query in spec["queries"]:
            assert query_path(layout, "duckdb", query).exists(), (layout, query)


def test_view_sql_local_copy_and_s3_direct_read():
    from duckdb_engine import view_sql

    local = {"dir": "data/bench/silver_day_m/silver_events", "version": "00000-abc"}
    assert view_sql("silver_events", local) == (
        "create view silver_events as select * from iceberg_scan("
        "'data/bench/silver_day_m/silver_events', allow_moved_paths = true, version = '00000-abc')"
    )
    s3 = {
        **local,
        "s3_location": "s3://lake/bench/silver_day_m/silver_events/",
        "s3_region": "us-east-1",
    }
    assert view_sql("silver_events", s3) == (
        "create view silver_events as select * from iceberg_scan("
        "'s3://lake/bench/silver_day_m/silver_events/', version = '00000-abc')"
    )
