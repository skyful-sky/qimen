from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from qimen_lab.calendar import pillars, luck_cycles
from qimen_lab.data.common import ROOT
from qimen_lab.natal.almanac import terms, lunar_key, month, luck_pillar
from qimen_lab.natal.bazi import natal_facts, relations
from qimen_lab.natal.catalog import HEALTH
from qimen_lab.natal.matrix import table, generate
from qimen_lab.natal.moments import Birth
from qimen_lab.natal.ziwei_features import mainstream
from qimen_lab.natal.qimen_features import facts, day_palace


def test_stems_and_boundary_switches_match_original():
    for t in terms(2000)[0][2:]:
        for sec in (-1, 0, 1):
            w = t + timedelta(seconds=sec)
            assert month(w)[:2] == pillars(w)[:2]
    dt = datetime(1985, 1, 1, 23, 3)
    b = Birth(19850101, 2, 0, int(dt.replace(tzinfo=UTC).timestamp()), 0, 0.0, 15.0)
    for mode in ("zi", "standard", "boundary"):
        for c, day, hours, _ in b.grid(mode):
            assert lunar_key(c, day, hours[0], 2, 0)[0] == c.pillars(
                "zi_start" if mode == "zi" else "midnight"
            )
    t = dt.replace(hour=4, minute=0)
    v = next(e for e in luck_cycles(t, "female") if e["start"] <= 2040 <= e["end"])
    assert v["pillar"] == luck_pillar(19850101, 2, 2, 2040)
    with pytest.raises(ValueError):
        luck_pillar(19850101, 2, 2, 0)


def test_auditable_evaluators_and_three_columns():
    r = table()
    assert len(r.index) == len({a.rule_id for a in r.rules}) == 489
    assert sum(r.mask("SS", "YS")) == 121
    assert "支穿" in relations("甲子", "辛未") and "入墓" in relations("甲子", "辛未")
    assert "支沖" in relations("甲子", "丙午")
    assert "干合" in relations("甲子", "己巳")
    assert "支刑" in relations("乙亥", "丁亥")
    assert "支合" in relations("甲子", "丁丑")
    assert "主克賓" in relations("戊戌", "甲子")
    assert not any(
        "時" in n for g, n in natal_facts(("甲子", "丁丑", "丙戌")) if g == "MP"
    )
    with pytest.raises(ValueError):
        r.mask("unregistered")
    with pytest.raises(ValueError):
        r.vector({("ZP", "日主通根"): 2})
    assert r.classical(np.zeros((1, 489)), HEALTH, ["QT"])[0] == 0.5
    with pytest.raises(ValueError):
        r.classical(np.full((1, 489), 2.0), HEALTH, ["QT"])


def test_flight_periods_and_no_fake_qimen():
    key = (19850413, 3, 1, "split")
    r = mainstream(key, 0)
    assert not any(k.startswith(("限", "歲", "雙")) for g, k in r if g == "FX")
    with_year = mainstream(key, 2040)
    assert set(r).issubset(with_year)
    assert facts(None) == {}
    p = day_palace(
        {
            "day_gz": "甲子",
            "xun_yi": "戊",
            "palaces": [
                {"palace": 5, "sky_stem": "戊"},
                {"palace": 2, "sky_stem": "庚"},
            ],
        }
    )
    assert p["palace"] == 2


@pytest.mark.skipif(
    not all(
        (ROOT / p).exists()
        for p in (
            "data/raw/ziwei-doushu/lib/ziwei/patterns.ts",
            "data/raw/mingyu/src/systems/bazi/climate-match.ts",
            "node_modules/tsx",
        )
    ),
    reason="未下載原生排盤",
)
def test_full_marginal_checks():
    b = Birth(20000430, 0)
    grid = generate([b, b])
    assert grid.x.shape == (24, 489)
    assert grid.rows.tolist() == [0, 0]
    assert np.all(grid.x[:, table().mask("DY", "YS", "QM")] == 0)
    assert np.all(np.abs(grid.x[:, table().mask("QT")]).sum(axis=1) == 1)
    assert np.allclose(grid.mean()[0], grid.x.mean(axis=0))
    assert len(grid.score(HEALTH, ["TJ", "NT"])) == 2
    with pytest.raises(ValueError):
        grid.reduce(np.ones(20))
