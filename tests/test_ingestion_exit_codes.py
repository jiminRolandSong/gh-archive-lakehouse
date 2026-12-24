"""백필·내려받기 스크립트의 종료 코드 테스트.

한 시간이라도 실패하면 종료 코드가 1이어야, 뒤에 이어 붙인 명령이 빠진 데이터로 계속하지 않는다.
네트워크와 AWS는 가짜로 바꿔 부르지 않는다.
"""

import sys
from types import SimpleNamespace

import backfill
import download_hours
import pytest


def exit_code(main) -> int:
    with pytest.raises(SystemExit) as stopped:
        main()
    return stopped.value.code


@pytest.mark.parametrize(("failed_hour", "expected"), [(None, 0), ("2026-07-22-9", 1)])
def test_backfill_exit_code(monkeypatch, failed_hour, expected):
    fake_boto3 = SimpleNamespace(client=lambda *args, **kwargs: None)
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    monkeypatch.setattr(
        backfill,
        "invoke_hour",
        lambda client, hour: f"{'FAIL' if hour == failed_hour else 'ok  '} {hour}",
    )
    monkeypatch.setattr(sys, "argv", ["backfill.py", "2026-07-22"])
    assert exit_code(backfill.main) == expected


@pytest.mark.parametrize(("failed_hour", "expected"), [(None, 0), ("2026-07-22-9", 1)])
def test_download_exit_code(monkeypatch, tmp_path, failed_hour, expected):
    monkeypatch.setattr(
        download_hours,
        "download",
        lambda hour, dest: f"{'FAIL' if hour == failed_hour else 'ok  '} {hour}",
    )
    monkeypatch.setattr(
        sys, "argv", ["download_hours.py", "2026-07-22", "--dest", str(tmp_path)]
    )
    assert exit_code(download_hours.main) == expected
