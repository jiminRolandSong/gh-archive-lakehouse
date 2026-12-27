"""grafana/dashboards/*.json이 ADR-036의 규칙을 지키는지 확인한다 (Grafana 접속 없음)."""

import json
import re
from pathlib import Path

import pytest

FILES = sorted((Path(__file__).parents[1] / "grafana" / "dashboards").glob("*.json"))
DATASOURCES = {"gh-archive-cloudwatch", "gh-archive-athena"}


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.stem)
def test_dashboard_follows_adr_036(path):
    text = path.read_text(encoding="utf-8")
    dashboard = json.loads(text)
    targets = [target for panel in dashboard["panels"] for target in panel["targets"]]

    assert dashboard["refresh"] == ""  # 자동 새로고침 없음
    assert not re.search(r"(?<!\d)\d{12}(?!\d)", text)  # AWS 계정 ID 없음
    assert {target["datasource"]["uid"] for target in targets} <= DATASOURCES
    for target in targets:
        if "rawSQL" in target:
            tables = re.findall(r"\b(gh_archive_\w+)\.", target["rawSQL"])
            assert set(tables) == {"gh_archive_gold"}
            assert target["connectionArgs"]["resultReuseEnabled"] is True


def test_dashboard_files_exist():
    assert [path.stem for path in FILES] == ["activity", "pipeline"]
