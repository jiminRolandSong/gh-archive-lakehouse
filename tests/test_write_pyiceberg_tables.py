"""2차 변형 테이블 쓰기 스크립트의 계산 부분 테스트 (AWS·PyIceberg 없음).

확인이 틀리면 파일이나 행 그룹 수가 다른 테이블로 E2·E3를 재게 되어 비교가 무효가 된다.
"""

from common import LAYOUTS
from write_pyiceberg_tables import (
    LAYOUTS_DIR,
    PYICEBERG_LAYOUTS,
    ROW_GROUP_ROWS,
    expected_row_groups,
    table_problems,
    target_location,
)

# bench/results/files_silver_day_m_*: 7월 20~26일 하루 행 수
M_DAY_ROWS = [3968948, 3958927, 3927554, 3881678, 3983981, 4063884, 4064217]


def test_every_day_gets_about_24_row_groups():
    assert {expected_row_groups(n) for n in M_DAY_ROWS} == {23, 24}


def test_target_location_uses_source_bucket():
    assert (
        target_location(
            "s3://lake/bench/silver_day_s/silver_events/", "silver_day_rg24", "s"
        )
        == "s3://lake/bench/silver_day_rg24_s/silver_events"
    )


def test_table_problems():
    good = [{"record_count": n, "row_groups": expected_row_groups(n)} for n in (10, 20)]
    assert table_problems(good, [20, 10]) == []
    assert table_problems(good, [10, 20, 30])  # 하루가 빠짐
    assert table_problems(good, [10, 21])  # 행이 빠짐
    one_big_group = [{"record_count": ROW_GROUP_ROWS * 2, "row_groups": 1}]
    assert table_problems(one_big_group, [ROW_GROUP_ROWS * 2])


def without_comments(layout: str) -> str:
    text = (LAYOUTS_DIR / layout / "select_day.sql").read_text(encoding="utf-8")
    return "\n".join(line for line in text.splitlines() if not line.startswith("--"))


def test_layouts_differ_only_in_row_order():
    plain = without_comments("silver_day_rg24").strip()
    ordered = without_comments("silver_day_sorted").strip()
    assert ordered == plain + "\norder by repo_id, created_at, event_id"


def test_layouts_are_registered_and_share_the_e3_query():
    for layout in PYICEBERG_LAYOUTS:
        assert LAYOUTS[layout]["tables"] == ["silver_events"]
        assert "q6_one_repo" in LAYOUTS[layout]["queries"]
