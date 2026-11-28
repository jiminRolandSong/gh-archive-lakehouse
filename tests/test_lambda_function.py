"""수집 Lambda의 시간 계산과 S3 키 테스트 (AWS 접속 없음).

시간을 잘못 고르면 매시 수집이 조용히 엉뚱한 파일을 받거나 같은 파일만 받는다.
키가 틀리면 Athena 외부 테이블이 새 파일을 못 읽는다.
"""

from datetime import UTC, datetime

import pytest
from lambda_function import build_s3_key, previous_hour, resolve_hour
from stage_s3_layout import s3_key


def test_previous_hour_is_one_hour_before():
    now = datetime(2026, 11, 28, 15, 20, tzinfo=UTC)
    assert previous_hour(now) == "2026-11-28-14"


def test_previous_hour_crosses_midnight():
    now = datetime(2026, 11, 28, 0, 15, tzinfo=UTC)
    assert previous_hour(now) == "2026-11-27-23"


def test_previous_hour_has_no_zero_padding():
    now = datetime(2026, 7, 22, 10, 5, tzinfo=UTC)
    assert previous_hour(now) == "2026-07-22-9"


def test_target_hour_overrides_now():
    now = datetime(2026, 11, 28, 15, 20, tzinfo=UTC)
    assert resolve_hour({"target_hour": "2026-07-22-14"}, now) == "2026-07-22-14"
    assert resolve_hour({}, now) == "2026-11-28-14"


@pytest.mark.parametrize(
    "bad", ["2026-07-22-24", "2026-07-22", "2026-02-30-1", "../2026-07-22-1", "x"]
)
def test_bad_target_hour_is_rejected(bad):
    with pytest.raises(ValueError):
        resolve_hour({"target_hour": bad}, datetime(2026, 11, 28, tzinfo=UTC))


def test_s3_key_pads_hour_folder_only():
    assert (
        build_s3_key("2026-07-22-9")
        == "raw/year=2026/month=07/day=22/hour=09/2026-07-22-9.json.gz"
    )


def test_s3_key_matches_manual_upload_layout():
    # 7월 raw는 stage_s3_layout.py로 손으로 올렸다. Lambda가 올리는 키와 같아야 한다.
    for hour in ["2026-07-01-0", "2026-07-22-14", "2026-12-31-23"]:
        assert build_s3_key(hour) == s3_key(hour)


def test_backfill_skips_hours_not_finished():
    from backfill import finished_hours

    hours = ["2026-11-28-6", "2026-11-28-7", "2026-11-28-8"]
    now = datetime(2026, 11, 28, 7, 58, tzinfo=UTC)
    # 6시는 07:00에 끝났다. 7시는 08:00에 끝나므로 아직이다.
    assert finished_hours(hours, now) == ["2026-11-28-6"]
    assert finished_hours(hours, datetime(2026, 11, 28, 8, 0, tzinfo=UTC)) == [
        "2026-11-28-6",
        "2026-11-28-7",
    ]
