"""변형 테이블 한 번에 만들기의 계산 부분 테스트 (AWS 접속 없음).

문 나누기가 틀리면 SQL 파일의 단계가 빠지거나 두 문이 하나로 붙어 실패한다.
OPTIMIZE 판단이 틀리면 고정 테이블을 쓸데없이 바꾸거나(스냅샷이 바뀜) 파일을 합치지 못한다.
행 수 확인을 못 알아보면 행이 다른 테이블을 그대로 측정하게 된다.
"""

import pytest
from make_layout_tables import (
    LAYOUTS_DIR,
    SCALES,
    VARIANT_LAYOUTS,
    bucket_from_location,
    first_keyword,
    is_row_count_check,
    max_files_per_partition,
    split_statements,
    step_label,
)


def test_split_statements_keeps_comments_and_drops_comment_only_chunks():
    text = """-- 머리 주석

-- 1/2 첫 문
select 1;

-- (여기서 터미널) 안내만 있는 조각

-- 2/2 둘째 문
select 2;
"""
    statements = split_statements(text)
    assert len(statements) == 2
    assert step_label(statements[0]) == "1/2 첫 문"
    assert step_label(statements[1]) == "2/2 둘째 문"
    assert not statements[1].endswith(";")


@pytest.mark.parametrize(
    ("layout", "expected"),
    [
        ("silver_nopart", ["create", "select", "select", "select"]),
        ("silver_hourly", ["create", "select", "select", "select"]),
        ("bronze_day", ["create", "select", "optimize", "select", "select"]),
    ],
)
def test_layout_sql_files_split_into_expected_steps(layout, expected):
    for scale in SCALES:
        text = (LAYOUTS_DIR / layout / f"{scale}.sql").read_text(encoding="utf-8")
        statements = split_statements(text)
        assert [first_keyword(s) for s in statements] == expected, (layout, scale)
        assert "<LAKE_BUCKET>" in statements[0]  # 위치는 첫 문(만들기)에만 있다
        # 단계 이름은 머리 주석이 아니라 '-- 1/4 ...' 줄에서 온다
        assert step_label(statements[0]).startswith("1/")


def test_variant_layouts_have_sql_for_every_scale():
    for layout in VARIANT_LAYOUTS:
        for scale in SCALES:
            assert (LAYOUTS_DIR / layout / f"{scale}.sql").exists()


def test_is_row_count_check():
    assert is_row_count_check(["hourly_events", "silver_day_events"])
    assert is_row_count_check(["bench_events", "bronze_events"])
    assert not is_row_count_check(["data_files", "records"])
    assert not is_row_count_check(["silver_events"])


def test_max_files_per_partition():
    columns = ["day", "data_files", "records"]
    assert max_files_per_partition(columns, [["2026-07-22", "1", "9"]]) == 1
    assert max_files_per_partition(columns, [["a", "1", "9"], ["b", "3", "9"]]) == 3
    assert max_files_per_partition(["snapshot_id"], [["1"]]) == 0


def test_bucket_from_location():
    assert bucket_from_location("s3://lake/bench/silver_day_s/silver_events") == "lake"
    with pytest.raises(ValueError):
        bucket_from_location("/local/path")
