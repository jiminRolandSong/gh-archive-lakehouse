"""Snowflake 기준값 측정의 계산 부분 테스트 (Snowflake 접속 없음).

크레딧 계산은 비용 표에 그대로 쓰이므로 틀리면 비용 숫자가 조용히 어긋난다.
결과 해시·순서 섞기 테스트는 tests/test_common.py로 옮겼다.
"""

from snowflake_native import billed_credits, scan_stats


def test_cold_query_pays_minimum_60_seconds():
    assert billed_credits(5.0, True, 1, 60) == 60 / 3600


def test_warm_query_pays_only_its_time():
    assert billed_credits(5.0, False, 1, 60) == 5 / 3600


def test_long_cold_query_pays_its_time():
    assert billed_credits(90.0, True, 1, 60) == 90 / 3600


def test_scan_stats_weights_cache_by_bytes():
    # 연산자 통계 형식 (GET_QUERY_OPERATOR_STATS의 operator_statistics)
    operators = [
        {
            "io": {"bytes_scanned": 300, "percentage_scanned_from_cache": 1.0},
            "pruning": {"partitions_scanned": 3, "partitions_total": 4},
        },
        {
            "io": {"bytes_scanned": 100, "percentage_scanned_from_cache": 0.0},
            "pruning": {"partitions_scanned": 1, "partitions_total": 1},
        },
    ]
    stats = scan_stats(operators)
    assert stats["bytes_scanned"] == 400
    assert stats["percentage_scanned_from_cache"] == 0.75
    assert stats["partitions_scanned"] == 4
    assert stats["partitions_total"] == 5
    assert stats["table_scans"] == 2


def test_scan_stats_handles_missing_fields():
    # 아무것도 안 읽은 연산자(예: 메타데이터만으로 답한 경우)에도 깨지지 않아야 한다.
    assert scan_stats([{}])["percentage_scanned_from_cache"] == 0
