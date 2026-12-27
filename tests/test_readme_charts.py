"""README 그림 테스트: 그림에 쓰는 칸이 결과에 있고, 불안정한 칸은 막는지 확인한다."""

import json

import pytest

pytest.importorskip("matplotlib")  # CI에는 matplotlib이 없다 (requirements-bench.txt)

from dashboard_data import OUTPUT_FILE
from readme_charts import bar_values, find_layout, value_text
from readme_charts_text import EXPERIMENT_PANELS, WORDS

DATA = json.loads(OUTPUT_FILE.read_text(encoding="utf-8"))


def test_every_panel_has_stable_values():
    for panel in EXPERIMENT_PANELS:
        values = bar_values(find_layout(DATA, panel), panel["measure"])
        assert all(value > 0 for value in values)


def test_unstable_cell_is_rejected():
    # E1 Athena S 콜드는 2차에서 불안정이었다
    panel = EXPERIMENT_PANELS[0] | {"scale": "S"}
    with pytest.raises(ValueError, match="불안정"):
        find_layout(DATA, panel)


def test_value_text():
    assert value_text(26.58, "time", WORDS["en"]) == "26.6 s"
    assert value_text(0.054, "time", WORDS["ko"]) == "0.05초"
    assert value_text(262.623, "scan", WORDS["en"]) == "262.6 MB"
