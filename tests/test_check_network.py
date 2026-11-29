"""매일 작업 네트워크 확인의 판정 부분 테스트 (네트워크 접속 없음).

판정이 틀리면 ADR-003의 관문(NAT 경로가 되는가)을 잘못 통과시키거나 막는다.
"""

import urllib.error

import check_network
from check_network import failed, http_status, probe


def test_probe_records_success_and_failure():
    assert probe(lambda: 200)["ok"] is True
    result = probe(lambda: 1 / 0)
    assert result["ok"] is False
    assert "ZeroDivisionError" in result["detail"]


def test_failed_lists_only_failures():
    results = {
        "aws_sts": {"ok": True},
        "aws_glue": {"ok": False},
        "internet_claude_api": {"ok": False},
    }
    assert failed(results) == ["aws_glue", "internet_claude_api"]


def test_http_error_response_counts_as_reachable(monkeypatch):
    # 인증 없이 부르면 401·404가 온다. 응답이 왔으면 경로는 열려 있는 것이다.
    def fake_urlopen(request, timeout):
        raise urllib.error.HTTPError(request.full_url, 404, "Not Found", {}, None)

    monkeypatch.setattr(check_network.urllib.request, "urlopen", fake_urlopen)
    assert http_status("https://api.anthropic.com") == 404


def test_connection_error_is_a_failure(monkeypatch):
    def fake_urlopen(request, timeout):
        raise urllib.error.URLError("timed out")

    monkeypatch.setattr(check_network.urllib.request, "urlopen", fake_urlopen)
    assert probe(lambda: http_status("https://api.anthropic.com"))["ok"] is False
