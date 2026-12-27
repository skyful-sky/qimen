"""球賽只認排定開球、主客身分及完場。英超的三項價格另與獨立賽程核對。"""

from __future__ import annotations

import csv
import io
import re
from collections import defaultdict
from datetime import datetime
from zoneinfo import ZoneInfo

from .core import PLAN, instant, number, predict, require, sha, stamp, uid, window
from .markets import INVALID, gamma_quote

ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/eng.1/scoreboard"
FOOT = "https://football-data.co.uk"
LONDON = ZoneInfo("Europe/London")
SIDES = ("home", "away")
LINES = ("home", "draw", "away")


def club(s):
    """只為比較兩來源隊名而去掉常見俱樂部字尾。"""
    s = re.sub(r"\b(?:afc|fc)\b", "", s.casefold())
    name = " ".join(s.split())
    require(bool(name) and len(name) < 60, "球隊名稱無法核對")
    return name


def match(e):
    (c,) = e["competitions"]
    require(uid(c["id"]) == uid(e["id"]) and len(c["competitors"]) == 2, "非單一場賽事")
    pair = {v["homeAway"]: v for v in c["competitors"]}
    require(
        set(pair) == set(SIDES) and pair["home"]["id"] != pair["away"]["id"], "主客不明"
    )
    return [pair[k] for k in SIDES]


def epl(markets, events, now):
    fixtures = defaultdict(list)
    for e in events:
        try:
            s = e["status"]["type"]
            if (
                s["name"] != "STATUS_SCHEDULED"
                or s["state"] != "pre"
                or s["completed"] is not False
            ):
                continue
            pair = match(e)
            names = tuple(club(v["team"]["displayName"]) for v in pair)
            fixtures[instant(e["date"]), names].append((uid(e["id"]), pair))
        except INVALID:
            continue
    buckets = defaultdict(list)
    for m in markets:
        try:
            if m["sportsMarketType"] != "moneyline":
                continue
            meta = m["marketMetadata"]
            require(meta["opticOddsMarketId"] == "moneyline_3-way", "非主和客市場")
            due, info = gamma_quote(m, now, sport=True)
            event = m["events"][0]
            require(
                re.fullmatch(
                    r"epl-[a-z0-9]+-[a-z0-9]+-\d{4}-\d{2}-\d{2}", event["slug"]
                )
                and due == instant(event["startTime"]) == instant(m["gameStartTime"]),
                "非同期英超",
            )
            fixture = meta["opticOddsFixtureId"]
            require(re.fullmatch("[A-Za-z0-9]{5,40}", fixture), "賽程代號錯誤")
            buckets[info["parent"], fixture, due].append(
                (
                    meta["opticOddsSelectionLine"],
                    uid(m["id"]),
                    club(meta["opticOddsSelection"]),
                    info,
                )
            )
        except INVALID:
            continue
    candidates = []
    for (parent, fixture, due), rows in buckets.items():
        try:
            by = {k: (mid, name, info) for k, mid, name, info in rows}
            require(
                len(rows) == 3
                and set(by) == set(LINES)
                and len({r[1] for r in rows}) == 3,
                "非完整三項",
            )
            names = tuple(by[k][1] for k in SIDES)
            ((key, pair),) = fixtures[due, names]
            codes = [c["team"]["abbreviation"] for c in pair]
            require(
                all(re.fullmatch("[A-Z0-9]{2,5}", s) for s in codes), "隊名縮寫無效"
            )
            z = [by[k][2] for k in LINES]
            evidence = {
                "parent": parent,
                "fixture": fixture,
                "markets": [by[k][0] for k in LINES],
                "teams": [uid(c["id"]) for c in pair],
                "codes": codes,
                "quote": [i["quote"] for i in z],
                "updated": min(i["updated"] for i in z),
                "bids": [i["bid"] for i in z],
                "asks": [i["ask"] for i in z],
            }
            candidates.append(predict("epl", key, due, evidence))
        except INVALID:
            continue
    return candidates


def final_epl(f, e):
    if f["key"] != "epl:" + uid(e["id"]):
        return None
    pair = match(e)
    require([uid(c["id"]) for c in pair] == f["evidence"]["teams"], "球隊變更")
    status = e["status"]["type"]
    if status["name"] in {"STATUS_CANCELED", "STATUS_CANCELLED"}:
        return {"y": None, "status": "cancelled"}
    if (
        status["name"] != "STATUS_FULL_TIME"
        or status["state"] != "post"
        or status["completed"] is not True
    ):
        return None
    if stamp(instant(e["date"])) != f["due"]:
        return {"y": None, "status": "rescheduled"}
    return score(pair[0]["score"], pair[1]["score"])


def score(h, a):
    require(all(re.fullmatch(r"\d{1,2}", str(i)) for i in (h, a)), "比分不完整")
    x, y = int(h), int(a)
    return {"y": int(x > y), "status": "FT", "goals": [x, y]}


def division_time(row):
    t = datetime.strptime(row["Date"] + " " + row["Time"], "%d/%m/%Y %H:%M").replace(
        tzinfo=LONDON
    )
    require(t.utcoffset() == t.replace(fold=1).utcoffset(), "不明夏令時間")
    season = (t.year - (t.month < 7)) % 100
    return t, f"{season:02d}{(season + 1) % 100:02d}"


def read_csv(data):
    text = data.decode("utf-8-sig", errors="replace")
    rows = csv.DictReader(io.StringIO(text, newline=""))
    require(
        {"Div", "Date", "Time", "HomeTeam", "AwayTeam"} <= set(rows.fieldnames or []),
        "賽程欄位不符",
    )
    return list(rows)


def fixture_id(season, league, teams):
    return sha("|".join([season, league, *teams]).encode())[:32]


def domestic(rows, now):
    lo, hi = window(now)
    out = []
    for r in rows:
        try:
            if r["Div"] not in PLAN["leagues"] or any(
                r.get(k) for k in ("FTHG", "FTAG", "FTR")
            ):
                continue
            t, season = division_time(r)
            if not lo <= t <= hi:
                continue
            teams = [r[k] for k in ["HomeTeam", "AwayTeam"]]
            require(
                teams[0] != teams[1]
                and all(
                    re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .'&()-]{0,49}", n)
                    for n in teams
                ),
                "隊名異常",
            )
            quote = [number(r["Avg" + k]) for k in "HDA"]
            evidence = {
                "season": season,
                "league": r["Div"],
                "teams": teams,
                "quote": quote,
            }
            out.append(
                predict("football", fixture_id(season, r["Div"], teams), t, evidence)
            )
        except INVALID:
            continue
    return out


def final_domestic(f, r):
    info = f["evidence"]
    if info["league"] != r["Div"] or info["teams"] != [r["HomeTeam"], r["AwayTeam"]]:
        return None
    t, season = division_time(r)
    if season != info["season"] or r.get("FTR") not in ("H", "D", "A"):
        return None
    result = score(r["FTHG"], r["FTAG"])
    h, a = result["goals"]
    require(r["FTR"] == ("H" if h > a else "A" if h < a else "D"), "終場比分與標記矛盾")
    return result if stamp(t) == f["due"] else {"y": None, "status": "rescheduled"}
