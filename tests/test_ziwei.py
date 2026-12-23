from datetime import date
from pathlib import Path
import shutil
import pytest
from qimen_lab.ziwei import sanhe, tianji

ROOT = Path(__file__).resolve().parents[1]


def test_mainstream_chart_includes_four_transformations():
    c = sanhe(date(2000, 2, 19), 6, "male")
    assert c["life"] == "申"
    assert c["class"] == "水二局"
    assert c["mutagens"] == {"天同": "忌", "武曲": "權", "太陽": "祿", "太陰": "科"}
    assert len(c["palaces"]) == 12
    with pytest.raises(ValueError):
        sanhe(date(2000, 2, 19), 13, "male")


@pytest.mark.skipif(not (ROOT / "node_modules/tsx").exists() or not shutil.which("node")
                    or not (ROOT / "data/raw/ziwei-doushu").exists(), reason="須先安裝天紀離線依賴")
def test_renhuai_entry_runs_patterns_and_rejects_invalid_birth():
    chart, = tianji([(date(2000, 2, 19), 6, "male")], ROOT)
    assert chart["life"] == "申"
    assert len(chart["palaces"]) == 12
    assert isinstance(chart["patterns"], list)
    assert {s["sihua"] for p in chart["palaces"] for s in p["stars"] if s.get("sihua")} == set("禄权科忌")
    with pytest.raises(ValueError):
        tianji([(date(2000, 2, 19), 12, "male")], ROOT)
