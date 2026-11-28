"""시간 파일 이름 목록 테스트.

누락 확인(설계 §7 #12)과 규모 정의(ADR-016)가 이 목록에 기대므로,
개수와 이름 형식이 틀리면 데이터가 빠진 것을 놓친다.
"""

from datetime import date

from check_hour_sizes import hours_in_month, total_size
from download_hours import hours_between


def test_july_has_744_hours():
    hours = hours_in_month(2026, 7)
    assert len(hours) == 31 * 24
    assert hours[0] == "2026-07-01-0"
    assert hours[-1] == "2026-07-31-23"


def test_hour_names_have_no_zero_padding():
    # GH Archive 파일 이름은 시간에 0을 붙이지 않는다: 2026-07-22-9.json.gz
    assert "2026-07-22-9" in hours_in_month(2026, 7)
    assert "2026-07-22-09" not in hours_in_month(2026, 7)


def test_leap_february():
    assert len(hours_in_month(2028, 2)) == 29 * 24


def test_m_scale_is_seven_days():
    # M = 2026-07-20 ~ 07-26 (ADR-016), 양 끝 포함
    hours = hours_between(date(2026, 7, 20), date(2026, 7, 26))
    assert len(hours) == 7 * 24
    assert hours[0] == "2026-07-20-0"
    assert hours[-1] == "2026-07-26-23"


def test_hours_between_same_day():
    assert len(hours_between(date(2026, 7, 22), date(2026, 7, 22))) == 24


def test_total_size_prefers_content_range():
    # Range 요청이 성공하면 Content-Length는 1이고 전체 크기는 "/" 뒤에 있다
    headers = {"Content-Range": "bytes 0-0/21830838", "Content-Length": "1"}
    assert total_size(headers) == 21830838


def test_total_size_falls_back_to_content_length():
    assert total_size({"Content-Length": "500"}) == 500


def test_total_size_missing_headers_is_zero():
    assert total_size({}) == 0
