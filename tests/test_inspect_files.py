"""파일·행 그룹 구조 기록의 계산 부분 테스트 (DuckDB·파일 없음).

스냅샷 확인이 틀리면 지난 스냅샷의 파일까지 세어 파일 수·바이트를 잘못 기록한다.
칸 크기 합계가 틀리면 레이아웃끼리 크기 차이의 원인을 잘못 설명한다.
"""

import pytest
from inspect_files import (
    current_snapshot_summary,
    partition_of,
    snapshot_problems,
    total_column_sizes,
)

METADATA = {
    "current-snapshot-id": 2,
    "snapshots": [
        {"snapshot-id": 1, "summary": {"total-data-files": "1"}},
        {
            "snapshot-id": 2,
            "summary": {
                "total-data-files": "2",
                "total-records": "30",
                "total-files-size": "300",
            },
        },
    ],
}


def test_current_snapshot_summary_picks_current():
    summary = current_snapshot_summary(METADATA)
    assert summary["snapshot_id"] == 2
    assert summary["total-data-files"] == "2"


def test_current_snapshot_summary_rejects_missing():
    with pytest.raises(ValueError):
        current_snapshot_summary({"current-snapshot-id": 9, "snapshots": []})


def test_snapshot_problems():
    summary = current_snapshot_summary(METADATA)
    files = [
        {"record_count": 10, "file_bytes": 100},
        {"record_count": 20, "file_bytes": 200},
    ]
    assert snapshot_problems(summary, files) == []
    # 지난 스냅샷 파일이 하나 더 섞이면 세 값이 모두 어긋난다
    extra = files + [{"record_count": 5, "file_bytes": 50}]
    assert len(snapshot_problems(summary, extra)) == 3


def test_partition_of():
    assert (
        partition_of("created_at_day=2026-07-22/a.parquet")
        == "created_at_day=2026-07-22"
    )
    assert partition_of("a.parquet") == ""


def test_total_column_sizes_sums_files_and_sorts():
    per_file = [
        [
            {
                "column_name": "a",
                "compressed_bytes": 1,
                "uncompressed_bytes": 2,
                "encodings": "RLE, PLAIN",
            },
            {
                "column_name": "b",
                "compressed_bytes": 5,
                "uncompressed_bytes": 9,
                "encodings": "PLAIN",
            },
        ],
        [
            {
                "column_name": "a",
                "compressed_bytes": 10,
                "uncompressed_bytes": 20,
                "encodings": "PLAIN, RLE / BIT_PACKED",
            },
        ],
    ]
    totals = total_column_sizes(per_file)
    assert [t["column_name"] for t in totals] == ["a", "b"]
    assert totals[0]["compressed_bytes"] == 11
    assert totals[0]["uncompressed_bytes"] == 22
    # 파일마다 순서만 다른 목록은 낱개로 합친다
    assert totals[0]["encodings"] == "BIT_PACKED, PLAIN, RLE"
