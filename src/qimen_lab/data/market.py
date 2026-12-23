"""Polymarket。只以結算價確定結果，基準來自另外查詢的歷史價格。"""

from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
import gzip
import json
import re
import time

from .common import RAW, ROOT, store, compress, get_bytes, anonymize

GAMMA = "https://gamma-api.polymarket.com/markets"
HISTORY = "https://data-api.polymarket.com/v2/prices-history"
MKT = json.loads((ROOT / "configs/market_sample.json").read_bytes())
CACHE = RAW / "markets"


def epoch(s):
    t = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if t.tzinfo is None:
        raise ValueError("時間缺時區")
    return int(t.timestamp())


def candidate(m):
    if not (
        m.get("closed")
        and m.get("events")
        and m.get("clobTokenIds")
        and m.get("outcomePrices")
        and m.get("closedTime")
        and m.get("createdAt")
        and m.get("endDate")
        and m.get("acceptingOrdersTimestamp")
    ):
        return
    if [x.lower() for x in json.loads(m["outcomes"])] != ["yes", "no"]:
        return
    prices = list(map(float, json.loads(m["outcomePrices"])))
    if prices not in ([0.0, 1.0], [1.0, 0.0]):
        return
    created, opened, close, settled = map(
        epoch,
        (m["createdAt"], m["acceptingOrdersTimestamp"], m["endDate"], m["closedTime"]),
    )
    anchor = close - 3600 * MKT["anchor_hours"]
    token = json.loads(m["clobTokenIds"])[0]
    if (
        opened < created - 3600
        or opened > close - 3600 * MKT["age_hours"]
        or settled <= anchor
        or not re.fullmatch("[0-9]{1,80}", token)
    ):
        return
    return dict(
        id=int(m["id"]),
        parent=anonymize("gamma", m["events"][0]["id"]),
        token=token,
        created=created,
        opened=opened,
        scheduled=close,
        settled=settled,
        anchor=anchor,
        y=int(prices[0]),
    )


def windows():
    for y in range(int(MKT["start"][:4]), int(MKT["end"][:4]) + 1):
        for m in range(1, 13):
            if not MKT["start"] <= f"{y}-{m:02d}" <= MKT["end"]:
                continue
            for d in MKT["days"]:
                yield datetime(y, m, d, tzinfo=UTC)


def page(day):
    path = CACHE / "index" / f"{day.date()}.gz"
    if not path.exists():
        end = min(
            day + timedelta(days=3),
            datetime(day.year + (day.month == 12), day.month % 12 + 1, 1, tzinfo=UTC),
        )
        spec = dict(
            closed="true",
            limit=MKT["limit"],
            order=MKT["order"],
            ascending="true",
            end_date_min=day.strftime("%Y-%m-%dT00:00:00Z"),
            end_date_max=(end - timedelta(seconds=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
        )
        data = json.loads(get_bytes(GAMMA, params=spec))
        rows = [r for market in data if (r := candidate(market))]
        if not all(
            int(day.timestamp()) <= r["scheduled"] < int(end.timestamp()) for r in rows
        ):
            raise ValueError("Gamma 時窗不符")
        store(path, compress({"n": len(data), "rows": rows}))
        time.sleep(0.22)
    return json.loads(gzip.decompress(path.read_bytes()))


def read_quote(payload, anchor, opened):
    values = []
    for row in payload["data"]:
        stamp = int(row["timestamp"])
        bucket = int(row["resolution_seconds"])
        p = float(row["price"])
        if (
            0 <= bucket
            and opened <= stamp
            and stamp + bucket <= anchor
            and anchor - stamp <= 86400 * MKT["max_quote_age_days"]
            and 0 <= p <= 1
        ):
            values.append((stamp, bucket, p))
    return max(values, default=None)


def quote(row):
    anchor = row["anchor"]
    path = CACHE / "prices" / str(row["id"] // 10000) / f"{row['id']}.json"
    if not path.exists():
        data = json.loads(
            get_bytes(
                HISTORY,
                params={
                    "tokenId": row["token"],
                    "as_of": anchor - 6 * 3600,
                    "limit": 2,
                },
                timeout=25,
                attempts=2,
            )
        )
        result = read_quote(data, anchor, row["opened"])
        store(path, json.dumps([anchor, result]).encode())
        time.sleep(0.34)
    stamp, record = json.loads(path.read_bytes())
    if stamp != anchor:
        raise ValueError("查價時間改變")
    return record


def safe(fun, arg):
    try:
        return fun(arg)
    except Exception as exc:
        code = getattr(getattr(exc, "response", None), "status_code", None)
        print(
            "錯誤",
            fun.__name__,
            arg.date() if fun == page else arg["id"],
            type(exc).__name__,
            code,
            flush=True,
        )
        return None


def collect():
    rows = {}
    with ThreadPoolExecutor(2) as pool:
        for i, res in enumerate(pool.map(lambda t: safe(page, t), windows()), 1):
            if res:
                rows.update({m["id"]: m for m in res["rows"]})
            if i % 25 == 0:
                print("索引", i, len(rows), flush=True)
    good = 0
    with ThreadPoolExecutor(3) as pool:
        for i, r in enumerate(pool.map(lambda a: safe(quote, a), rows.values()), 1):
            good += int(r is not None)
            if i % 100 == 0:
                print("報價", i, len(rows), good, flush=True)
    print("完成", len(rows), good)


def snapshot():
    """只讀匿名索引與報價。按時間窗計算內容摘要，不封存題目文字或任何使用者名稱。"""
    from .common import archive, stable_bytes
    from collections import defaultdict

    rows = []
    raw = 0
    seen = set()
    locks = {}
    anchors = defaultdict(set)
    for day in windows():
        path = CACHE / "index" / f"{day.date()}.gz"
        data = json.loads(gzip.decompress(path.read_bytes()))
        raw += data["n"]
        verify = []
        for row in data["rows"]:
            mid = row["id"]
            if mid in seen:
                raise ValueError("合約重複")
            seen.add(mid)
            anchors[row["parent"]].add(row["anchor"])
            p = CACHE / "prices" / str(mid // 10000) / f"{mid}.json"
            anchor, q = json.loads(p.read_bytes())
            if anchor != row["anchor"]:
                raise ValueError("報價鎖定時刻不符")
            verify.append([mid, anchor, q])
            if q is None:
                continue
            stamp, bucket, v = q
            if not (
                row["opened"] <= stamp
                and 0 <= bucket
                and stamp + bucket <= anchor < row["settled"]
                and 0 <= anchor - stamp <= 86400 * MKT["max_quote_age_days"]
                and 0 <= v <= 1
            ):
                raise ValueError("價格觀察跨過預測時間")
            rows.append(
                dict(
                    uid=anonymize("contract", mid),
                    parent=row["parent"],
                    created=row["created"],
                    opened=row["opened"],
                    ts=anchor,
                    scheduled=row["scheduled"],
                    settled=row["settled"],
                    quote_time=stamp,
                    resolution=bucket,
                    quote=v,
                    y=row["y"],
                )
            )
        locks[str(day.date())] = stable_bytes([data, verify])
    archive("market", locks)
    filtered = [r for r in rows if len(anchors[r["parent"]]) == 1]
    counts = dict(
        windows=len(locks),
        raw=raw,
        candidates=len(seen),
        without_prior=len(seen) - len(rows),
        multi_date_parent_rows=len(rows) - len(filtered),
        valid=len(filtered),
        event_groups=len(set(r["parent"] for r in filtered)),
    )
    return filtered, counts


def clean():
    import pandas as pd

    rows, audit = snapshot()
    return pd.DataFrame(rows), audit


if __name__ == "__main__":
    collect()
    print(snapshot()[1])
