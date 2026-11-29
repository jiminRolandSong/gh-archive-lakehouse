"""고정 테이블 받기의 경로 계산 테스트 (AWS 접속 없음).

경로가 어긋나면 DuckDB가 메타데이터 안의 s3:// 경로를 로컬 사본에 대응시키지 못한다 (스파이크 #8).
"""

from pathlib import Path

import pytest
from fetch_tables import local_path_for, metadata_file_name, split_s3_uri


def test_split_s3_uri():
    assert split_s3_uri("s3://lake/bench/silver_day_s/silver_events/") == (
        "lake",
        "bench/silver_day_s/silver_events/",
    )


def test_split_s3_uri_rejects_other_schemes():
    with pytest.raises(ValueError):
        split_s3_uri("/tmp/silver_events")


def test_local_path_keeps_relative_layout():
    prefix = "bench/silver_day_s/silver_events/"
    key = prefix + "data/abc/created_at_day=2026-07-22/f.parquet"
    assert local_path_for(key, prefix, Path("out")) == Path(
        "out/data/abc/created_at_day=2026-07-22/f.parquet"
    )


def test_local_path_rejects_keys_outside_table():
    with pytest.raises(ValueError):
        local_path_for("bench/other/x.parquet", "bench/silver_day_s/", Path("out"))


def test_metadata_file_name():
    uri = "s3://lake/bench/silver_day_s/silver_events/metadata/00000-abc.metadata.json"
    assert metadata_file_name(uri) == "00000-abc.metadata.json"
