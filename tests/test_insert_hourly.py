"""silver_hourly INSERT 스크립트의 계산 부분 테스트 (AWS 접속 없음).

구간 파라미터가 어긋나면 시간이 빠지거나 겹쳐 silver_day와 행이 달라진다.
빈 테이블 판정이 틀리면 두 번 넣어 행이 두 배가 된다.
"""

from insert_hourly import HOURS, LAYOUT_DIR, hour_parameters, table_is_empty


def test_hour_parameters_are_consecutive_one_hour_ranges():
    assert hour_parameters(0) == ["0", "1"]
    assert hour_parameters(167) == ["167", "168"]
    # 앞 구간의 끝 = 다음 구간의 시작 (빠지거나 겹치는 시간이 없다)
    for hour in range(HOURS["m"] - 1):
        assert hour_parameters(hour)[1] == hour_parameters(hour + 1)[0]


def test_hours_cover_each_scale_period():
    # ADR-016: XS = 1시간, S = 하루, M = 7일
    assert HOURS == {"xs": 1, "s": 24, "m": 168}


def test_table_is_empty():
    assert table_is_empty({"current-snapshot-id": -1})
    assert table_is_empty({})
    assert table_is_empty({"current-snapshot-id": None})
    assert not table_is_empty({"current-snapshot-id": 1593588239951527266})


def test_insert_sql_has_two_parameters_and_reads_matching_scale():
    for scale in HOURS:
        sql = (LAYOUT_DIR / f"insert_{scale}.sql").read_text(encoding="utf-8")
        body = "\n".join(line for line in sql.splitlines() if not line.startswith("--"))
        assert body.count("?") == 2
        assert f"gh_archive_bench_silver_hourly_{scale}.silver_events" in body
        assert f"gh_archive_bench_silver_day_{scale}.silver_events" in body
        assert "insert into" in body
