"""使用實際賽事與已結算合約的公開摘錄，全程離線。"""

from __future__ import annotations

import json
from copy import deepcopy
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest

from qimen_lab.prospective.announcements import Visible
from qimen_lab.prospective.core import ROOT, instant, stamp
from qimen_lab.prospective.markets import final_market, markets
from qimen_lab.prospective.sources import download, evaluate, requests
from qimen_lab.prospective.sports import domestic, epl, final_epl


@pytest.fixture
def demo():
    return json.loads((ROOT / "tests/fixtures/prospective/public.json").read_bytes())


def test_open_sources_dedup_and_timeout(demo):
    now = instant(demo["as_of"])
    feeds = demo["open"]
    fresh, settled, _ = evaluate(feeds, now, [])
    assert not settled and len(fresh["polymarket"]) == 19 and len(fresh["epl"]) == 1
    assert not fresh["metaculus"] and not fresh["football"]
    assert not markets(feeds["polymarket"], now + timedelta(minutes=31))
    assert not markets(feeds["polymarket"], now - timedelta(days=1))
    quotes = feeds["epl"]
    schedule = feeds["schedule/20261230"]
    assert not epl(quotes[:2], schedule, now)
    assert not epl(quotes, [], now)
    assert not epl(quotes, schedule + schedule, now)
    assert not epl(quotes, demo["closed"]["schedule/20261226"], now)
    assert not epl(quotes, schedule, now + timedelta(hours=20))
    a = fresh["epl"][0]
    assert a["key"] == "epl:401879191" and a["evidence"]["codes"] == ["FUL", "ARS"]
    assert a["p"] == a["p0"] == pytest.approx(0.14 / (0.14 + 0.215 + 0.655))
    assert a["abstain"] is True and a["route"] == "T0"
    assert final_epl(a, schedule[0]) is None
    assert not domestic(demo["closed"]["final/2627/E1"], now - timedelta(days=12))


def test_market_missing_or_disputed(demo):
    now = instant(demo["as_of"])
    m = demo["open"]["polymarket"][0]
    for k in [
        "conditionId",
        "bestBid",
        "acceptingOrders",
        "updatedAt",
        "volume24hr",
        "closed",
        "outcomePrices",
    ]:
        assert not markets([{x: y for x, y in m.items() if x != k}], now)
    assert not markets([{**m, "umaResolutionStatus": "disputed"}], now)
    assert not markets([{**m, "closed": True}], now)
    assert not markets([{**m, "outcomePrices": "[NaN,NaN]"}], now)
    p = markets([m], now)[0]
    assert final_market(p, m, now) is None
    assert not markets(demo["closed"]["results/polymarket/0"], now)


def test_only_final_results(demo):
    now = instant(demo["as_of"])
    archive = demo["closed"]
    pending = []
    for x in archive["results/polymarket/0"]:
        f = {
            "key": "polymarket:" + x["id"],
            "due": x["endDate"],
            "evidence": {"condition": x["conditionId"]},
        }
        pending.append(f)
        assert final_market(f, x, instant(x["endDate"])) is None
        assert final_market(f, {**x, "resolutionStatus": None}, now) is None
        assert final_market(f, {**x, "acceptingOrders": True}, now) is None
        assert final_market(f, {**x, "conditionId": ""}, now) is None
    item = archive["results/metaculus/0"][0]
    meta = {
        "key": "metaculus:" + str(item["id"]),
        "due": item["question"]["scheduled_resolve_time"],
        "evidence": {"question": str(item["question"]["id"])},
    }
    pending.append(meta)
    e = archive["schedule/20261226"][0]
    sport = {
        "key": "epl:" + e["id"],
        "due": stamp(instant(e["date"])),
        "evidence": {"teams": [x["id"] for x in e["competitions"][0]["competitors"]]},
    }
    pending.append(sport)
    fresh, settled, _ = evaluate(archive, now, pending)
    assert not any(fresh.values())
    assert [settled[x["key"]]["y"] for x in pending[:2]] == [1, 0]
    assert meta["key"] not in settled
    assert settled[sport["key"]] == {"y": 1, "status": "FT", "goals": [2, 0]}
    duplicate = deepcopy(archive)
    duplicate["schedule/20261226"].append(e)
    assert sport["key"] not in evaluate(duplicate, now, pending)[1]
    req = requests(now, pending)
    params = parse_qs(urlsplit(req["results/polymarket/0"]).query)
    assert set(params["id"]) == {"8029149", "8029140"} and params["closed"] == ["true"]
    assert parse_qs(urlsplit(req["results/metaculus/0"]).query)["ids"] == [
        str(item["id"])
    ]
    assert len([k for k in req if k.startswith("schedule/")]) == 6


def test_untrusted_content_and_no_offsite():
    blocked = (
        "script",
        "style",
        "nav",
        "footer",
        "aside",
        "form",
        "noscript",
        "iframe",
    )
    markup = "".join(f"<{t}>不可採用</{t}>" for t in blocked)
    assert Visible().text(
        markup + '<div class="site-footer">頁尾</div><p>公告</p>'
    ) == ["公告"]
    assert Visible(home=True).text(
        "廣告" + '<div class="entry-content">公告' + markup + "</div>"
    ) == ["公告"]
    for url in (
        "http://hkjfma.org/",
        "https://hkjfma.org.example.com",
        "https://hkjfma.org@other.example",
        "file:///",
    ):
        with pytest.raises(ValueError):
            download(url, 0)
