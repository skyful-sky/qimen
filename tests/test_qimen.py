from datetime import datetime
from pathlib import Path

import pytest
from qimen_lab.calendar import chart_clock
from qimen_lab.qimen import hour_chart, ju_kin, kin_chart, natal_chart

ROOT = Path(__file__).resolve().parents[1]
requires_charts = pytest.mark.skipif(
    not (ROOT / "data/raw/kinqimen/config.py").exists(), reason="未下載鎖定引擎"
)


@requires_charts
def test_both_zhi_run_systems_are_available():
    t = datetime(2024, 1, 20, 21, 52)
    clock = chart_clock(t, "Asia/Hong_Kong")
    before = ju_kin(t, ROOT, "zhirun")
    second = hour_chart(clock, ROOT, "zhirun")
    assert before[2] == "小寒"
    assert second["term"] == "大寒"
    assert len(second["palaces"]) == 9
    birth = natal_chart(clock, ROOT)
    assert birth["anchor"] == "birth" and birth["chart"]["term"] == "小寒"


@requires_charts
def test_full_upstream_hour_and_minute_charts():
    for unit in ["hour", "minute"]:
        result = kin_chart(datetime(2024, 2, 4, 16, 40), ROOT, unit=unit)
        assert len(result["地盤"]) == 9
        assert all(len(result[k]) == 8 for k in "門星神")
        assert result["節氣"] == "立春"


def test_require_explicit_time_and_method():
    with pytest.raises(ValueError):
        kin_chart(datetime(2024, 3, 5), ROOT, unit="invalid")
    with pytest.raises(ValueError):
        ju_kin(datetime(2024, 3, 5), ROOT, "invalid")
    with pytest.raises(ValueError):
        hour_chart(chart_clock(datetime(2024, 3, 5), "UTC"), ROOT, "invalid")
