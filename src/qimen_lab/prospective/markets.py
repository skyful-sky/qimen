"""只從公開結構欄位取得報價與正式終值。不傳遞題目文字或外部指令。"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime, timedelta

from .core import PLAN, instant, number, predict, require, stamp, uid, window

GAMMA = "https://gamma-api.polymarket.com/markets"
META = "https://www.metaculus.com/api/posts/"
INVALID = (KeyError, ValueError, IndexError, TypeError, OverflowError, AttributeError)


def series(value):
    if isinstance(value, str):
        value = json.loads(value)
    require(isinstance(value, list), "選項非列表")
    return value


def gamma_quote(m, now, *, sport=False):
    """市場必須接受下單、有雙邊報價、無爭議而且報價新鮮。"""
    cfg = PLAN["gamma"]
    (event,) = m["events"]
    for x in (m, event):
        require(
            x["active"] is True
            and x["closed"] is False
            and x["archived"] is False
            and not x.get("ended")
            and not x.get("live")
            and not x.get("closedTime"),
            "非活躍合約",
        )
    require(
        m["enableOrderBook"] is True
        and m["acceptingOrders"] is True
        and m.get("resolutionStatus") in (None, "active")
        and not m.get("umaResolutionStatus")
        and not series(m.get("umaResolutionStatuses") or []),
        "已停止或有爭議",
    )
    updated = instant(m["updatedAt"])
    due = instant(m["endDate"])
    lo, hi = window(now)
    require(
        lo <= due <= hi
        and instant(m["acceptingOrdersTimestamp"]) <= updated <= now
        and now - updated <= timedelta(minutes=cfg["max_age_minutes"]),
        "時距或資料時效不符",
    )
    require(series(m["outcomes"]) == ["Yes", "No"], "非二元正向合約")
    p, q = map(number, series(m["outcomePrices"]))
    bid, ask = number(m["bestBid"]), number(m["bestAsk"])
    spread = PLAN["epl"]["max_spread"] if sport else cfg["spread"]
    require(
        0 < bid <= p <= ask < 1
        and abs(p + q - 1) < 1e-8
        and ask - bid <= spread + 1e-9,
        "雙邊價格不完整",
    )
    require(re.fullmatch("0x[0-9a-f]{64}", m["conditionId"]), "合約識別缺漏")
    evidence = {
        "parent": uid(event["id"]),
        "condition": m["conditionId"],
        "updated": stamp(updated),
        "quote": p,
        "bid": bid,
        "ask": ask,
    }
    return due, evidence


def markets(rows, now):
    """按 24 小時量排序，同一母題只會寫入最前一個合格市場。"""
    candidates = []
    for m in rows:
        try:
            due, info = gamma_quote(m, now)
            event = m["events"][0]
            if (
                m.get("gameStartTime")
                or m.get("sportsMarketType")
                or event.get("gameId")
            ):
                continue
            for t in [event.get("startTime"), m.get("eventStartTime")]:
                if t:
                    require(instant(t) >= window(now)[0], "事件已提早開始")
            cfg = PLAN["gamma"]
            v = number(m["volume24hr"])
            if (
                v < cfg["min_volume_24h"]
                or min(info["quote"], 1 - info["quote"]) + 1e-12 < cfg["min_side"]
            ):
                continue
            info["volume24h"] = v
            candidates.append(predict("polymarket", uid(m["id"]), due, info))
        except INVALID:
            continue
    return sorted(
        candidates,
        key=lambda x: (-x["evidence"]["volume24h"], int(x["key"].split(":")[1])),
    )


def metaculus(rows, now):
    result = []
    lo, hi = window(now)
    for item in rows:
        try:
            q = item["question"]
            if not (
                item["curation_status"] == "approved"
                and item["status"] == q["status"] == "open"
                and item["resolved"] is False
                and q["type"] == "binary"
                and q.get("resolution") is None
                and not q.get("resolution_set_time")
                and not q.get("actual_resolve_time")
                and not item.get("actual_resolve_time")
            ):
                continue
            require(uid(q["post_id"]) == uid(item["id"]), "題號不一致")
            due = instant(q["scheduled_resolve_time"])
            close = min(
                instant(t)
                for t in [
                    q["scheduled_close_time"],
                    q.get("actual_close_time"),
                    item.get("actual_close_time"),
                ]
                if t
            )
            require(lo <= close <= due <= hi, "預測或結算時間不符")
            agg = q["aggregations"]["recency_weighted"]["latest"]
            no, yes = map(number, agg["forecast_values"])
            t = datetime.fromtimestamp(number(agg["start_time"]), UTC)
            require(
                instant(q["open_time"]) <= t <= now
                and instant(q["cp_reveal_time"]) <= now
                and agg.get("end_time") is None
                and number(agg["forecaster_count"]) > 0
                and abs(yes + no - 1) < 1e-8
                and 0 < yes < 1,
                "缺公開共識",
            )
            result.append(
                predict(
                    "metaculus",
                    uid(item["id"]),
                    due,
                    {
                        "question": uid(q["id"]),
                        "close": stamp(close),
                        "updated": stamp(t),
                        "quote": yes,
                    },
                )
            )
        except INVALID:
            continue
    return result


def final_market(forecast, row, now):
    """只採明確已結算的二元結果。對應不符、未決或資訊被隱藏便繼續等待。"""
    feed, key = forecast["key"].split(":")
    if uid(row["id"]) != key:
        return None
    info = forecast["evidence"]
    if feed == "polymarket":
        if (
            row["conditionId"] != info["condition"]
            or row["closed"] is not True
            or row["acceptingOrders"] is not False
            or series(row["outcomes"]) != ["Yes", "No"]
        ):
            return None
        t = instant(row["closedTime"])
        status = row.get("resolutionStatus") or row.get("umaResolutionStatus")
        if status in ("canceled", "cancelled", "invalid", "void"):
            y = None
        elif status == "resolved" and row.get("umaResolutionStatus") in (
            None,
            "resolved",
        ):
            pair = tuple(map(number, series(row["outcomePrices"])))
            if pair not in ((0, 1), (1, 0)):
                return None
            y = int(pair[0])
        else:
            return None
    elif feed == "metaculus":
        q = row["question"]
        if not (
            uid(q["id"]) == info["question"]
            and uid(q["post_id"]) == key
            and row["resolved"] is True
            and q["type"] == "binary"
            and row["status"] == q["status"] == "resolved"
        ):
            return None
        t = instant(q["actual_resolve_time"])
        status = q["resolution"]
        if status not in ("yes", "no", "annulled", "ambiguous"):
            return None
        y = {"yes": 1, "no": 0}.get(status)
    else:
        return None
    if t > now:
        return None
    return {"y": y, "status": status, "settled": stamp(t)}
