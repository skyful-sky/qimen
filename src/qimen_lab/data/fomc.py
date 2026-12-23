"""聯準會預定議息公告與 FRED 收盤對前收盤的非因果比較。"""

import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo
import pandas as pd

from ..organizer import sanitize
from .common import RAW, download, archive

SITE = "https://www.federalreserve.gov"
NEW_YORK = ZoneInfo("America/New_York")


def statements():
    for year in range(2017, 2021):
        hist = sanitize((RAW / f"fomc/history{year}.html").read_bytes())
        for a in hist.select("a[href]"):
            m = re.fullmatch(
                r"/newsevents/pressreleases/monetary(20\d{6})a\.htm", a["href"]
            )
            if (
                m
                and a.get_text(strip=True).lower() == "statement"
                and m[1][:4] == str(year)
            ):
                yield m[1], SITE + a["href"]
    soup = sanitize((RAW / "fomc/meetings.html").read_bytes())
    for a in soup.select("a[href]"):
        m = re.fullmatch(
            r"/newsevents/pressreleases/monetary(20\d{6})a\.htm", a["href"]
        )
        if (
            m
            and a.get_text(strip=True).lower() == "html"
            and "statement" in a.parent.parent.get_text(" ", strip=True).lower()
        ):
            yield m[1], SITE + a["href"]


def collect(offline=False):
    rows = {}
    for year in range(2017, 2021):
        url = f"{SITE}/monetarypolicy/fomchistorical{year}.htm"
        rows[url] = download(f"fomc/history{year}.html", url, offline)
    for day, url in sorted(set(statements())):
        rows[url] = download(f"fomc/{day}.html", url, offline)
        if not offline:
            time.sleep(0.40)
    if len(rows) < 20:
        raise ValueError("預定議息會議連結不全")
    archive("statements", rows)
    print("議息聲明及歷史索引", len(rows))


def at_14(day, blob):
    body = " ".join(sanitize(blob).get_text(" ", strip=True).split())
    match = re.search(r"For release at 2:00 p\.m\. (E[DS]T)", body, re.I)
    instant = datetime.strptime(day + "1400", "%Y%m%d%H%M").replace(tzinfo=NEW_YORK)
    if (
        match
        and match[1].upper() == instant.tzname()
        and "fomc statement" in body.lower()
    ):
        return instant


def clean():
    x = (
        pd.read_csv(RAW / "fomc/close.csv")
        .dropna()
        .set_index("observation_date")
        .sort_index()
        .SP500
    )
    if not x.index.is_unique or not x.gt(0).all():
        raise ValueError("收盤資料不合規")
    rows = []
    days = sorted(set(statements()))
    for day, _ in days:
        t = at_14(day, (RAW / f"fomc/{day}.html").read_bytes())
        if not t or t.date().isoformat() not in x.index:
            continue
        i = x.index.get_loc(t.date().isoformat())
        if i < 21:
            continue
        # 所有普通控制變數都在公告前，最後一個值為上一個交易日收盤。
        returns = x.iloc[i - 21 : i].pct_change().dropna()
        rows.append(
            dict(
                uid=int(day),
                ts=int(t.timestamp()),
                lat=38.893,
                lon=-77.045,
                lag=returns.iloc[-1],
                momentum=returns.mean(),
                volatility=returns.std(),
                y=int(x.iloc[i] > x.iloc[i - 1]),
            )
        )
    return pd.DataFrame(rows), {"statements": len(days), "valid": len(rows)}


if __name__ == "__main__":
    collect()
