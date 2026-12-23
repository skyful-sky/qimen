"""逐場機率、主場歷史及地震時點配對。地震不把配對時刻標為實際的無震日。"""

from __future__ import annotations
from calendar import monthrange
from datetime import datetime, UTC
from functools import lru_cache
import hashlib
import json
import random

import numpy as np
import pandas as pd

from .common import CONFIG, RAW, SEED, anonymize
from .feeds import sources

ALIAS = {
    "Hull": "Hull City",
    "Man United": "Man Utd",
    "Tottenham": "Spurs",
    "Sheffield United": "Sheffield Utd",
    "Milton Keynes Dons": "MK Dons",
    "Peterboro": "Peterborough",
    "Sheffield Weds": "Sheff Wed",
    "Bristol Rvs": "Bristol Rovers",
    "Crawley Town": "Crawley",
    "Fleetwood Town": "Fleetwood",
    "Newport County": "Newport",
}
OLDER = {
    "Aldershot": "Aldershot Town",
    "Macclesfield": "Macclesfield Town",
    "Torquay": "Torquay United",
    "Scunthorpe": "Scunthorpe United",
    "Yeovil": "Yeovil Town",
    "Carlisle": "Carlisle United",
    "Dag and Red": "Dagenham and Redbridge",
    "Hartlepool": "Hartlepool United",
    "Morecambe": "Morecambe",
    "Southend": "Southend United",
}


@lru_cache(1)
def venues():
    recent = json.loads((RAW / "venues/stadmap1").read_bytes())
    new = {r["shortName"]: (r["location"]["lat"], r["location"]["lon"]) for r in recent}
    old = {
        r.Team: (r.Latitude, r.Longitude)
        for r in pd.read_csv(RAW / "venues/footmap").itertuples()
    }
    if len(new) != 92 or any(not (49 < a < 57 and -6 < b < 2) for a, b in new.values()):
        raise ValueError("場地索引異常")
    return new, old


def home_ground(name, day):
    """只代表該時期一般主場。已知搬遷採新舊表切換。無法確認時不得借用城市中心。"""
    new, old = venues()
    if name == "Coventry" and day < 20210701:
        return new["Birmingham"]
    if name == "Everton" and day < 20250701 or name == "Brentford" and day < 20200731:
        return old[name]
    if name == "AFC Wimbledon" and day < 20201103:
        return old[name] if day < 20200701 else new["QPR"]
    if name == "York" and day < 20210216:
        return old["York City"]
    if name == "Harrogate" and day < 20201017:
        return new["Doncaster"]
    if name in OLDER:
        return old[OLDER[name]]
    return new.get(ALIAS.get(name, name), (np.nan, np.nan))


def fair_price(odds):
    odds = np.asarray(odds, dtype=float)
    if np.any((odds <= 1) | ~np.isfinite(odds)):
        raise ValueError("賠率須為大於一的有限十進位數")
    p = 1 / odds
    return p / p.sum(axis=-1, keepdims=True)


def club_id(team):
    return int(anonymize("english_club", team)[:8], 16)


def football():
    leagues = CONFIG["football"]["divisions"]
    frames = []
    for key, url, _ in sources("football"):
        path = RAW / key
        encoding = (
            "utf-8-sig" if path.read_bytes().startswith(b"\xef\xbb\xbf") else "cp1252"
        )
        x = pd.read_csv(
            path,
            encoding=encoding,
            usecols=[
                "Date",
                "Time",
                "HomeTeam",
                "AwayTeam",
                "FTHG",
                "FTAG",
                "FTR",
                "AvgH",
                "AvgD",
                "AvgA",
                "AvgCH",
                "AvgCD",
                "AvgCA",
                "Div",
            ],
        )
        x["season"] = 2000 + int(path.name[:2])
        if not x.Div.eq(path.stem.split("_")[-1]).all():
            raise ValueError("聯賽代碼不符")
        frames.append(x)
    d = pd.concat(frames, ignore_index=True)
    if d.duplicated(["Date", "HomeTeam", "AwayTeam"]).any():
        raise ValueError("重複賽事")
    results = np.where(d.FTHG > d.FTAG, "H", np.where(d.FTHG == d.FTAG, "D", "A"))
    if not d.FTR.eq(results).all() or d[["FTHG", "FTAG"]].isna().any().any():
        raise ValueError("實際比數或完賽狀態不符")
    times = pd.to_datetime(
        d.Date + " " + d.Time, format="%d/%m/%Y %H:%M"
    ).dt.tz_localize("Europe/London", ambiguous="raise", nonexistent="raise")
    ts = times.dt.as_unit("s").astype("int64")
    dates = times.dt.strftime("%Y%m%d").astype(int)
    lat, lon = zip(*(home_ground(name, day) for name, day in zip(d.HomeTeam, dates)))
    close = fair_price(d[["AvgCH", "AvgCD", "AvgCA"]])
    ok = d[["AvgH", "AvgD", "AvgA"]].notna().all(axis=1)
    opening = np.full((len(d), 3), np.nan)
    opening[ok] = fair_price(d.loc[ok, ["AvgH", "AvgD", "AvgA"]])
    frame = pd.DataFrame(
        dict(
            uid=[anonymize("match", x) for x in zip(ts, d.HomeTeam, d.AwayTeam)],
            ts=ts,
            date=dates,
            season=d.season,
            league=d.Div.map(leagues.index),
            home=d.HomeTeam.map(club_id),
            away=d.AwayTeam.map(club_id),
            lat=lat,
            lon=lon,
            opening=opening[:, 0],
            opening_draw=opening[:, 1],
            closing=close[:, 0],
            closing_draw=close[:, 1],
            home_goals=d.FTHG.astype("int16"),
            away_goals=d.FTAG.astype("int16"),
            y=d.FTR.eq("H").astype(int),
        )
    )
    if len(set(frame.home) | set(frame.away)) != len(set(d.HomeTeam) | set(d.AwayTeam)):
        raise ValueError("球隊匿名代碼碰撞")
    mask = frame.lat.notna() & frame.lon.notna()
    if (
        not frame.loc[mask, "lat"].between(49, 57).all()
        or not frame.loc[mask, "lon"].between(-6, 2).all()
    ):
        raise ValueError("地理座標超出預設範圍")
    return frame, dict(
        valid=len(frame),
        geolocated=int(mask.sum()),
        unlocated=int((~mask).sum()),
        clubs=frame.home.nunique(),
        no_open=int((~ok).sum()),
        files=len(frames),
    )


def alternate(t, uid, lat, lon, points):
    """以個別事件固定種子從同月其他日均勻抽取，保留 UTC 時分秒和毫秒。"""
    dt = datetime.fromtimestamp(t // 1000, UTC)
    days = [i for i in range(1, monthrange(dt.year, dt.month)[1] + 1) if i != dt.day]
    seed = hashlib.sha256(f"{SEED}|{uid}|reference".encode()).digest()
    random.Random(seed).shuffle(days)
    for day in days:
        alt = t + (day - dt.day) * 86400000
        if (alt, lat, lon) not in points:
            return alt
    raise ValueError("同月無可用參照時刻")


def quake():
    parts = [
        pd.read_csv(
            RAW / key,
            usecols=["time", "latitude", "longitude", "mag", "type", "status", "id"],
        )
        for key, _, _ in sources("quake")
    ]
    d = pd.concat(parts, ignore_index=True)
    n = len(d)
    d = (
        d[
            (d.status == "reviewed")
            & (d["type"] == "earthquake")
            & (d.mag >= CONFIG["quake"]["magnitude"])
            & (d.time < "2026-01-01")
            & (d.time >= "1990-01-01")
        ]
        .dropna()
        .drop_duplicates("id")
    )
    if not (
        d.latitude.between(-90, 90)
        & d.longitude.between(-180, 180)
        & ((d.latitude != 0) | (d.longitude != 0))
    ).all():
        raise ValueError("USGS 座標異常")
    uid = d.id.map(lambda v: anonymize("usgs", v))
    ts = (
        pd.to_datetime(d.time, format="ISO8601", utc=True)
        .dt.as_unit("ms")
        .astype("int64")
    )
    points = set(zip(ts, d.latitude, d.longitude))
    if len(points) != len(d):
        raise ValueError("地震重複")
    refs = [
        alternate(t, u, lat, lon, points)
        for t, u, lat, lon in zip(ts, uid, d.latitude, d.longitude)
    ]
    # 內部單列表，展開為對稱兩列時才有條件指示值。不得把震級、烈度或時間次序交給分類器。
    out = pd.DataFrame(
        dict(
            uid=uid,
            ts=ts // 1000,
            ms=ts % 1000,
            ref=np.asarray(refs) // 1000,
            lat=d.latitude,
            lon=d.longitude,
            magnitude=d.mag,
        )
    )
    return out, dict(source=n, valid=len(out), pairs=len(out), collisions=0)


def paired(frame):
    """用兩個交換次序的比較，使條件機率的 T0 為精確 1/2。"""
    z = frame.drop(columns=["ref", "magnitude"])
    return pd.concat([z.assign(y=1), z.assign(ts=frame.ref, y=0)], ignore_index=True)
