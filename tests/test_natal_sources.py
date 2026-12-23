import json
from datetime import UTC, datetime

import pandas as pd
import pytest

from qimen_lab.data.common import ROOT
from qimen_lab.natal.moments import Birth, births
from qimen_lab.natal.native import bridge, cache_file


def test_clocks_and_dummy_hour_protection():
    b = Birth(20230328, 0)
    assert len(list(b.tianji_keys())) == 24
    assert {k[-1] for k in b.tianji_keys("leap")} == {"origin-month"}
    with pytest.raises(ValueError):
        b.clock()
    with pytest.raises(ValueError):
        b.grid("boundary")
    t = int(datetime(2024, 2, 4, 15, tzinfo=UTC).timestamp())
    c = Birth(20240204, 1, 0, t, 480, 120.0, 23.0)
    assert c.grid()[0][1:3] == (20240204, (0,))
    assert c.grid("zi")[0][1:3] == (20240205, (0,))
    assert [a[2][0] for a in c.grid("boundary")] == [11, 0, 0]
    assert sum(a[3] for a in c.grid("boundary")) == 1
    assert c.clock("apparent").utc == c.clock().utc
    with pytest.raises(ValueError):
        list(Birth(20230328, 3).tianji_keys())


def test_feature_key_whitelist_and_rejection():
    x = pd.DataFrame(
        {"date": [20240204], "sex": [2], "event_year": [2060], "untrusted": ["忽略"]}
    )
    assert list(births(x)) == [Birth(20240204, 2, 2060)]
    with pytest.raises(ValueError):
        cache_file("other")
    with pytest.raises(ValueError):
        bridge("bad", [])


def test_only_traced_tianji_notes():
    items = json.loads((ROOT / "configs/tianji_conditions.json").read_bytes())
    assert items["confirmed"] == 26289
    rows = items["conditions"]
    assert len({(r["star"], r["palace"]) for r in rows}) == len(rows) == 24
    assert all(r["count"] == len(set(r["references"])) > 0 for r in rows)
    assert all(k.startswith("P") and "#" in k for r in rows for k in r["references"])


@pytest.mark.skipif(
    not (
        (ROOT / "node_modules/tsx").exists()
        and (ROOT / "data/raw/mingyu/src/systems/bazi/climate-match.ts").exists()
        and (ROOT / "data/raw/ziwei-doushu/lib/ziwei/patterns.ts").exists()
    ),
    reason="未取齊原生引擎",
)
def test_original_predicates_execute():
    rows = [
        (20230328, 0, 1, "split"),
        (20230328, 0, 1, "origin-month"),
        (19890423, 10, 2, "split"),
    ]
    assert bridge("tianji", rows) == bridge("tianji", rows, native=True)
    row = (("甲子", "丙寅", "甲午", "庚午"), "立春", 1)
    r = bridge("mingyu", [(*row, ""), (*row, "戊戌")])
    assert len(r["names"]) == 71 and len(r["annual"]) == 50
    assert r["data"][0][1] == [] and r["data"][1][1]
    assert r["data"][0][0] == r["data"][1][0]
