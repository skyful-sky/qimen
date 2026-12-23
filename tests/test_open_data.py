"""無模擬人生、比分或結算結果。僅檢查抽樣與資料資格邊界。"""

from datetime import date, datetime, timedelta
from pathlib import Path
import json

import pytest

from qimen_lab.data import market, natal, wikidata as wd
from qimen_lab.data.common import anonymize
from qimen_lab.data.feeds import sources


def test_wikidata_plan():
    for y in (1810, 1844, 1900, 1919):
        sample = wd.grid(y)
        assert len(sample) == 52
        assert date(y, 1, 1) not in sample
        assert sample <= set(wd.dates(y))
        assert all(dt.year == y for dt in wd.dates(y))
    sparql = wd.query(wd.dates(1900))
    assert (
        sparql.count("wikibase:timePrecision") == 2
        and "?bp=11" in sparql
        and "?dp=11" in sparql
    )
    assert sparql.count("wd:Q1985727") == 2 and not any(
        k in sparql for k in ["Label", "Description", "schema:name"]
    )
    assert len(anonymize("wikidata", "Q5")) == 24


def test_coordinate_and_rating_rules():
    assert natal.coordinate("1E 5") == pytest.approx(1 + 5 / 60)
    assert natal.coordinate("0W34") == pytest.approx(-34 / 60)
    for invalid in ("90N01", "0N60", "181E00", "1Y2"):
        with pytest.raises(ValueError):
            natal.coordinate(invalid)
    t = datetime(2000, 1, 1)

    def ok(rate="AA", delta=37, lat=20, lon=50, relation="self"):
        return natal.admissible_adb_event(
            rate, t, t + timedelta(hours=delta), lat, lon, "death", relation
        )

    assert ok() and ok("A") and not ok("B")
    assert not ok(delta=36) and not ok(delta=-36)
    assert (
        not ok(lat=0, lon=0) and not ok(relation="relative") and not ok(relation=None)
    )


def test_dated_sampling_and_hashes():
    for source, n in [
        ("football", 35),
        ("east_asian", 1),
        ("quake", 12),
        ("cura", 6),
        ("venues", 2),
        ("fomc", 2),
    ]:
        urls = {url for _, url, _ in sources(source)}
        sums = json.loads(Path(f"configs/{source}.sha256.json").read_text())
        assert len(urls) == n and urls == sums.keys()
        assert all(len(v) == 64 for v in sums.values())
    assert len(set(market.windows())) == 350
    with pytest.raises(ValueError, match="缺時區"):
        market.epoch("2026-01-01")


def test_quote_leakage_barrier():
    # 測試時間桶邊界，價格為欄位域界。這裡沒有市場方向或結算結果。
    stamp = market.epoch("2026-01-01T00:00:00+00:00")
    row = {"timestamp": stamp, "resolution_seconds": 300, "price": 0}
    payload = {"data": [row]}
    assert market.read_quote(payload, stamp + 299, stamp - 1000) is None
    assert market.read_quote(payload, stamp + 300, stamp - 1000) == (stamp, 300, 0)
    assert market.read_quote(payload, stamp + 300, stamp + 1) is None
    assert market.read_quote(payload, stamp + 86400 * 15, stamp) is None
