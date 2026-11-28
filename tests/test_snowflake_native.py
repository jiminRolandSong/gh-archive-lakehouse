"""Snowflake 기준값 측정의 계산 부분 테스트 (Snowflake 접속 없음).

결과 해시는 4단계에서 다른 엔진 결과와 비교하는 기준이고, 크레딧 계산은 비용 표에 그대로 쓰이므로
틀리면 엔진 비교와 비용 숫자가 조용히 어긋난다.
"""

import random
from datetime import date
from decimal import Decimal

from snowflake_native import (
    billed_credits,
    normalize_value,
    result_fingerprint,
    round_orders,
)


def test_fingerprint_ignores_row_order():
    rows = [(1, date(2026, 7, 20), "bug"), (2, date(2026, 7, 21), "docs")]
    assert result_fingerprint(rows) == result_fingerprint(list(reversed(rows)))


def test_fingerprint_counts_rows_and_changes_with_values():
    count, digest = result_fingerprint([(1,), (2,)])
    assert count == 2
    assert digest != result_fingerprint([(1,), (3,)])[1]


def test_values_normalize_same_across_types():
    # Snowflake NUMBER는 Decimal, 다른 엔진은 int로 올 수 있다. 같은 문자열이어야 한다.
    assert normalize_value(Decimal("3")) == normalize_value(3) == "3"
    assert normalize_value(date(2026, 7, 1)) == "2026-07-01"
    assert normalize_value(None) == "NULL"


def test_cold_query_pays_minimum_60_seconds():
    assert billed_credits(5.0, True, 1, 60) == 60 / 3600


def test_warm_query_pays_only_its_time():
    assert billed_credits(5.0, False, 1, 60) == 5 / 3600


def test_long_cold_query_pays_its_time():
    assert billed_credits(90.0, True, 1, 60) == 90 / 3600


def test_round_orders_shuffle_but_keep_all_queries():
    names = ["q1", "q2", "q3", "q4"]
    orders = round_orders(names, 5, random.Random(0))
    assert len(orders) == 5
    assert all(sorted(order) == names for order in orders)
    assert len({tuple(order) for order in orders}) > 1
