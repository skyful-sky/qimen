"""受限公開端點。每次只批次查詢同源資料，不按回應內的連結繼續抓取。"""

from __future__ import annotations

import csv
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from http.client import HTTPException
from time import monotonic
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .announcements import HOME, POSTS, observe
from .core import PLAN, instant, require, sha, stamp, uid, window
from .markets import GAMMA, INVALID, META, final_market, markets, metaculus
from .sports import ESPN, FOOT, domestic, epl, final_domestic, final_epl, read_csv

ALLOWED = {urlsplit(x).netloc for x in (HOME, GAMMA, META, ESPN, FOOT)}
LIMIT = 3_000_000


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def query(url, **p):
    return url + "?" + urlencode(p, doseq=True)


def requests(now, pending):
    start, end = window(now)
    common = {
        "active": "true",
        "closed": "false",
        "end_date_min": stamp(start),
        "end_date_max": stamp(end),
        "order": "volume24hr",
        "ascending": "false",
        "limit": PLAN["gamma"]["limit"],
    }
    urls = {
        "polymarket": query(GAMMA, **common),
        "epl": query(
            GAMMA, **common, tag_id=PLAN["epl"]["tag"], sports_market_types="moneyline"
        ),
        "football": FOOT + "/fixtures.csv",
        "metaculus": query(
            META,
            statuses="open",
            forecast_type="binary",
            limit=100,
            with_cp="true",
            order_by="scheduled_resolve_time",
            scheduled_resolve_time__gte=start.date().isoformat(),
            scheduled_resolve_time__lte=(end + timedelta(days=1)).date().isoformat(),
        ),
        "hkjfma": HOME,
        "posts": query(
            POSTS,
            per_page=20,
            _fields="id,date_gmt,title",
            after=stamp(now - timedelta(days=90)),
        ),
    }
    dates = {
        (start + timedelta(days=j)).strftime("%Y%m%d")
        for j in range((end.date() - start.date()).days + 1)
    }
    old = set()
    due = defaultdict(list)
    for f in pending:
        t = instant(f["due"])
        if t > now:
            continue
        kind, key = f["key"].split(":")
        if kind == "football":
            info = f["evidence"]
            k = info["season"] + "/" + info["league"]
            urls["final/" + k] = FOOT + "/mmz4281/" + k + ".csv"
        elif kind == "epl":
            old.add(t.strftime("%Y%m%d"))
        elif kind in ("polymarket", "metaculus"):
            due[kind].append(uid(key))

    # 多年未決列分批輪查，不讓單一舊賽程拖慢新批次。
    def rotate(items, limit):
        x = sorted(items)
        if len(x) <= limit:
            return x
        start = (now.date().toordinal() * limit) % len(x)
        return (x + x)[start : start + limit]

    for date in sorted(dates | set(rotate(old, 10))):
        urls["schedule/" + date] = query(ESPN, dates=date)
    for kind, ids in due.items():
        ids = rotate(ids, 120)
        for start_at in range(0, len(ids), 20):
            chunk = ids[start_at : start_at + 20]
            urls[f"results/{kind}/{start_at}"] = (
                query(GAMMA, id=chunk, closed="true", limit=len(chunk))
                if kind == "polymarket"
                else query(META, ids=chunk, limit=len(chunk), with_cp="true")
            )
    return urls


def download(url, until):
    parsed = urlsplit(url)
    require(parsed.scheme == "https" and parsed.netloc in ALLOWED, "未授權端點")
    req = Request(
        url,
        headers={
            "User-Agent": "qimen-lab/1.0 (+https://github.com/skyful-sky/qimen)",
            "Accept-Encoding": "identity",
        },
    )
    left = until - monotonic()
    if left < 1:
        raise TimeoutError
    with build_opener(NoRedirect()).open(req, timeout=min(9, left)) as response:
        require(response.status == 200, "非成功回應")
        data = bytearray()
        while len(data) <= LIMIT:
            if monotonic() >= until:
                raise TimeoutError
            piece = response.read1(64 * 1024)
            if not piece:
                break
            data.extend(piece)
        require(0 < len(data) <= LIMIT, "回應空白或超額")
        date = parsedate_to_datetime(response.headers["Date"])
        lag = (datetime.now(UTC) - date).total_seconds()
        require(
            -120 <= lag <= 3600
            or parsed.netloc in ("hkjfma.org", "football-data.co.uk"),
            "來源快取過期",
        )
        return bytes(data), stamp(date)


def parse(name, raw):
    if name == "hkjfma":
        return raw.decode("utf-8")
    if name == "football" or name.startswith("final/"):
        return read_csv(raw)
    result = json.loads(raw)
    if name == "metaculus" or name.startswith("results/metaculus/"):
        result = result["results"]
    elif name.startswith("schedule/"):
        result = result["events"]
    require(
        isinstance(result, list) and all(isinstance(r, dict) for r in result),
        "來源結構有異",
    )
    return result


def collect(pending):
    """抓取失敗只傳遞簡短類別，絕不把頁面內容或外部錯誤寫入執行指令。"""
    start = datetime.now(UTC)
    urls = requests(start, pending)
    until = monotonic() + 40

    def get(item):
        name, url = item
        receipt = {"url": url}
        try:
            raw, date = download(url, until)
            data = parse(name, raw)
            receipt.update(
                http=200,
                date=date,
                sha256=sha(raw),
                count=None if name == "hkjfma" else len(data),
            )
            return name, data, receipt
        except HTTPError as exc:
            receipt.update(http=exc.code)
        except (TimeoutError, URLError, HTTPException, OSError) as exc:
            receipt.update(error=exc.__class__.__name__)
        except (*INVALID, UnicodeError, csv.Error, RecursionError):
            receipt.update(error="格式或時效")
        return name, None, receipt

    feeds = {}
    receipts = {}
    with ThreadPoolExecutor(max_workers=7) as pool:
        for name, rows, record in pool.map(get, urls.items()):
            receipts[name] = record
            if rows is not None:
                feeds[name] = rows
    return feeds, {"started": stamp(start), "sources": receipts}


def evaluate(feeds, now, pending):
    events = [row for k, v in feeds.items() if k.startswith("schedule/") for row in v]
    fresh = {
        "polymarket": markets(feeds.get("polymarket", []), now),
        "metaculus": metaculus(feeds.get("metaculus", []), now),
        "football": domestic(feeds.get("football", []), now),
        "epl": epl(feeds.get("epl", []), events, now),
    }
    announcements = observe(feeds.get("hkjfma", ""), feeds.get("posts", []), now)
    # 對前次發布的鍵逐一比對，只接受唯一一筆相符的正式結果。
    index = defaultdict(list)
    for name, rows in feeds.items():
        if name.startswith(("results/", "schedule/")):
            tag = "epl" if name.startswith("schedule/") else name.split("/")[1]
            for row in rows:
                try:
                    index[tag + ":" + uid(row["id"])].append(row)
                except INVALID:
                    continue
    settled = {}
    for f in pending:
        if instant(f["due"]) > now:
            continue
        key = f["key"]
        source = key.split(":")[0]
        try:
            if source == "football":
                info = f["evidence"]
                table = feeds.get("final/" + info["season"] + "/" + info["league"], [])
                matches = [v for row in table if (v := final_domestic(f, row))]
                if len(matches) != 1:
                    continue
                final = matches[0]
            else:
                (row,) = index[key]
                final = (
                    final_epl(f, row) if source == "epl" else final_market(f, row, now)
                )
            if final:
                settled[key] = final
        except INVALID:
            continue
    return fresh, settled, announcements
