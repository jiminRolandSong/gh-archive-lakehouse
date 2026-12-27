"""백필·내려받기 스크립트의 종료 코드 테스트.

한 시간이라도 실패하면 종료 코드가 1이어야, 뒤에 이어 붙인 명령이 빠진 데이터로 계속하지 않는다.
네트워크와 AWS는 가짜로 바꿔 부르지 않는다.
"""

import io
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


def test_backfill_reports_other_hours_when_one_call_raises(monkeypatch, capsys):
    """한 시간의 Lambda 호출이 예외를 던져도 나머지 23시간의 결과와 요약이 출력된다."""

    def invoke(FunctionName, InvocationType, Payload):
        if '"2026-07-22-9"' in Payload:
            raise TimeoutError("Read timeout")
        return {"Payload": io.BytesIO(b'{"bytes": 1000000}')}

    fake_client = SimpleNamespace(invoke=invoke)
    fake_boto3 = SimpleNamespace(client=lambda *args, **kwargs: fake_client)
    monkeypatch.setitem(sys.modules, "boto3", fake_boto3)
    monkeypatch.setattr(sys, "argv", ["backfill.py", "2026-07-22"])

    assert exit_code(backfill.main) == 1
    output = capsys.readouterr().out
    assert "FAIL 2026-07-22-9 (TimeoutError: Read timeout)" in output
    assert "ok   2026-07-22-23 1.0MB" in output
    assert "23/24 성공" in output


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
