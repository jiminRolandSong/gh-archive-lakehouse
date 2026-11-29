"""DuckDB 실행기의 계산 부분 테스트 (DuckDB·데이터 없음).

정식 측정 조건 검사가 틀리면 노트북 시간이 bench/results/에 섞이고(CLAUDE.md §5-14),
비용 계산이 틀리면 비용 표가 조용히 어긋난다.
"""

import pytest
from duckdb_engine import (
    QUERIES,
    QUERY_DIR,
    current_snapshot_id,
    iceberg_version,
    official_problems,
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


def test_official_allowed_only_on_clean_ec2():
    assert official_problems("Linux", "m7i.xlarge", "m7i.xlarge", False) == []


@pytest.mark.parametrize(
    ("system", "instance", "dirty"),
    [
        ("Windows", "m7i.xlarge", False),
        ("Linux", None, False),
        ("Linux", "m7i.large", False),
        ("Linux", "m7i.xlarge", True),
    ],
)
def test_official_blocked_elsewhere(system, instance, dirty):
    assert official_problems(system, instance, "m7i.xlarge", dirty) != []


def test_every_query_has_a_sql_file():
    assert sorted(p.stem for p in QUERY_DIR.glob("*.sql")) == sorted(QUERIES)
