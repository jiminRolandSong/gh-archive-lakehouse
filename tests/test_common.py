"""엔진 공용 함수 테스트 (bench/engines/common.py).

결과 해시는 엔진 간 정합성 검사(CLAUDE.md §5-7)의 기준이라, 틀리면 다른 결과를 같다고 보거나
같은 결과를 무효로 표시한다. 결과 파일은 추가만 해야 한다(§5-2).
"""

import json
import random
from datetime import date
from decimal import Decimal

from common import (
    append_result,
    normalize_value,
    result_fingerprint,
    round_orders,
    summarize,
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


def test_round_orders_shuffle_but_keep_all_queries():
    names = ["q1", "q2", "q3", "q4"]
    orders = round_orders(names, 5, random.Random(0))
    assert len(orders) == 5
    assert all(sorted(order) == names for order in orders)
    assert len({tuple(order) for order in orders}) > 1


def test_summarize_uses_median_min_max():
    assert summarize([3.0, 1.0, 2.0, 10.0, 2.5]) == {
        "median": 2.5,
        "min": 1.0,
        "max": 10.0,
    }


def test_append_result_keeps_existing_rows(tmp_path):
    out = tmp_path / "result.jsonl"
    append_result(out, {"query": "q1", "repeat": 1})
    append_result(out, {"query": "q1", "repeat": 2})
    rows = [json.loads(line) for line in out.read_text(encoding="utf-8").splitlines()]
    assert [r["repeat"] for r in rows] == [1, 2]
