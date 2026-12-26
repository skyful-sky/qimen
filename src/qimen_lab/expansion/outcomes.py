"""Wikidata 已記錄的時間、狀態與競爭類別。空值絕不轉成無事件。"""

from __future__ import annotations

import gzip
import hashlib
import json
from collections import Counter, defaultdict
from typing import NamedTuple

import pandas as pd

from ..data.common import ROOT
from ..vault import ensure
from . import fetch

PLAN = json.loads((ROOT / "configs/domains_protocol.json").read_bytes())
C = PLAN["constants"]
CAL = PLAN["time"]["calendar"]
DOB = PLAN["time"]["birth"]
TIMED = tuple(PLAN["sources"])
STATIC = tuple(PLAN["statuses"])
CONDITIONAL = tuple(PLAN["dated_status"])
TASKS = (
    tuple(f"{prefix}_{k}" for prefix in ("when", "which") for k in TIMED)
    + STATIC
    + CONDITIONAL
)


class Claim(NamedTuple):
    key: int
    value: int
    start: int
    end: int
    at: int
    cause: int
    degree: int
    child: int
    death: int
    nation: int


def rank(key, uid):
    return int.from_bytes(
        hashlib.sha256(f"{PLAN['seed']}|{key}|{uid}".encode()).digest()[:8], "big"
    )


def choose(d, uid, tag):
    return sorted(d)[rank(tag, uid) % len(d)]


def unique(values):
    a = set(values)
    return next(iter(a)) if len(a) == 1 else None


def contrast(items, case, control):
    a, b = bool(items.intersection(case)), bool(items.intersection(control))
    return int(a) if a != b else None


def classify(rows, by):
    """不輸出識別碼。未精確至年、缺失、相互矛盾時都不拿該欄當作正反標籤。"""
    index = defaultdict(list)
    for r in rows:
        index[r.key].append(r)
    obs = defaultdict(set)
    label = {}
    dated = {}
    died = unique(r.death for r in index[570] if r.death)

    def record(k, y):
        if y and by <= y <= fetch.CONFIG["latest_event"] and (not died or y <= died):
            obs[k].add(y)

    married = set()
    ended = defaultdict(set)
    for r in index[26]:
        if r.value == 1:
            record("marriage", r.start)
            married.add(1)
            if r.end and (not r.start or r.start <= r.end):
                if r.cause in C["divorce"]:
                    record("divorce", r.end)
                    ended[r.end].add(1)
                elif r.cause in C["death"]:
                    ended[r.end].add(0)
        elif r.value == -1:
            married.add(0)
    label["spouse"] = unique(married)
    if ended:
        label["divorced"] = unique(ended[min(ended)])
    for r in index[40]:
        record("birth_child", r.child)
    count = unique(int(r.value > 1) for r in index[1971] if r.value)
    if count is not None and (count or not index[40]):
        label["parent"] = count
    degrees = set()
    for r in index[69]:
        if r.value:
            record("enrolment", r.start)
            if r.degree or r.cause == 1054021:
                record("graduate", r.end)
            degrees.add(r.degree)
    for r in index[512]:
        if r.value:
            degrees.add(r.value)
            record("graduate", r.at)
    tiers = [i for i, terms in enumerate(C["degree"]) if degrees.intersection(terms)]
    if tiers:
        # 一次派組，巢狀兩種對比的個人和時段一致。
        label["degree"] = max(tiers)
    for pr, name, field in [
        (39, "position", "start"),
        (166, "award", "at"),
        (1050, "health", "start"),
        (1399, "conviction", "at"),
    ]:
        for r in index[pr]:
            if r.value:
                record(name, getattr(r, field))
    medical = any(r.value > 0 for r in index[1050])
    legal = any(r.value > 0 for r in index[1399])
    if medical != legal:
        label["medical_record"] = int(medical)
    places = defaultdict(set)
    for r in index[551]:
        if r.start and r.nation and r.value:
            places[r.start].add(r.nation)
    last = None
    for y in sorted(places):
        country = unique(places[y])
        if last and country and country != last:
            record("country_move", y)
        last = country
    if died and CAL[0] <= died < CAL[-1] and 15 <= died - by - 1 <= 90:
        for prop, k, t, a, b in [
            (1196, "accidental", "fatal_accident", "accident", "natural"),
            (509, "acute_cause", "acute_fatal", "acute", "cancer"),
        ]:
            val = contrast({r.value for r in index[prop]}, C[a], C[b])
            if val is not None:
                dated[k] = (died, val)
                if val:
                    record(t, died)
    money = defaultdict(set)
    for r in index[2218]:
        if r.at and r.value > 0 and by < r.at and (not died or r.at <= died):
            money[r.at].add(r.value)
    clean = [(y, unique(v)) for y, v in sorted(money.items()) if len(v) == 1]
    if len(clean) >= 2:
        (_, a), (y, b) = clean[:2]
        if a != b and CAL[0] <= y < CAL[-1] and 15 <= y - by - 1 <= 90:
            dated["wealth_up"] = (y, int(b > a))
    temporal = {}
    for k, events in obs.items():
        first = min(events)
        start = first // 5 * 5
        if (
            CAL[0] <= start < CAL[-1]
            and start - by - 1 >= 15
            and start + 4 - by - 1 <= 90
        ):
            temporal[k] = first
    return temporal, {k: v for k, v in label.items() if v is not None}, dated


def participants():
    checks = json.loads(fetch.LOCK.read_bytes())
    january = Counter()
    seen = set()
    rawcounts = Counter()
    records = {}
    for year in fetch.YEARS:
        for ds, probe in fetch.chunks(year):
            path = fetch.path(ds, probe)
            blob = gzip.decompress(path.read_bytes())
            ensure(
                checks[path.name] == hashlib.sha256(blob).hexdigest(),
                "開放來源版本不同",
            )
            seen.add(path.name)
            if probe:
                for d, count in json.loads(blob):
                    january[d % 100] += count
                continue
            for uid, dob, sex, area, *vals in json.loads(blob):
                ensure(dob // 10000 == year and dob % 10000 > 110, "日格不符")
                if uid not in records:
                    records[uid] = (dob, sex, set(), set())
                prev = records[uid]
                if prev is None:
                    continue
                if prev[:2] != (dob, sex):
                    records[uid] = None
                    continue
                prev[2].add(area)
                prev[3].add(Claim(*vals))
    ensure(seen == checks.keys() and len(january) == 10, "來源批次或探測日缺漏")
    summary = Counter()
    population = []
    for uid, entry in sorted(records.items()):
        if not entry:
            summary["conflicting"] += 1
            continue
        dob, sex, areas, claims = entry
        rawcounts.update(set(t.key for t in claims))
        timing, plain, dated = classify(claims, dob // 10000)
        groups = {
            k: v
            for k, v in zip(
                ("timing", "status", "dated"), (timing, plain, dated), strict=True
            )
            if v
        }
        if not groups:
            summary["no_endpoint"] += 1
            continue
        family = choose(groups, uid, "family")
        task = choose(groups[family], uid, "endpoint")
        endpoint = groups[family][task]
        year, y = {
            "status": (0, endpoint),
            "timing": (endpoint, -1),
            "dated": endpoint,
        }[family]
        anchor = year or dob // 10000
        observation = dict(
            uid=uid,
            date=dob,
            sex=sex,
            region=min(areas),
            multi=int(len(areas) > 1),
            family=family,
            task=task,
            value=y,
            year=year,
            band=anchor // 5 * 5,
            order=rank("cap", uid),
        )
        population.append(observation)
        summary[family] += 1
    ensure(sum(summary.values()) == len(records), "母體清點有異")
    janmean = sum(january[i] for i in range(2, 11)) / 9
    summary = dict(
        subjects=len(records),
        flow=dict(summary),
        properties=dict(rawcounts),
        january=dict(january),
        jan_ratio=january[1] / janmean,
        purged_all_jan1=True,
    )
    return pd.DataFrame(population), summary


def benchmark_tables(d):
    """每人共享同一時期。計時的兩條預測問題使用獨立的任務表，不把另一個終點傳給模型。"""
    for key in TASKS:
        if key.startswith(("when_", "which_")):
            typ, domain = key.split("_", 1)
            eligible = d.family == "timing"
            if typ == "when":
                eligible &= d.task == domain
        elif key.startswith("degree_"):
            eligible = d.task == "degree"
            if key == "degree_doctor":
                eligible &= d.value >= 1
            typ = "status"
        else:
            eligible = d.task == key
            typ = "status"
        frame = d[eligible].copy()
        count = len(frame)
        bound = PLAN["caps"][typ + "_per_band"]
        frame = (
            frame.sort_values(["band", "order", "uid"])
            .groupby("band", sort=False)
            .head(bound)
            .copy()
        )
        if typ == "when":
            event = frame.band + frame.uid.map(
                lambda uid: rank("exposure", uid) % 5
            ).astype(int)
            frame["y"] = (event == frame.year).astype(int)
            frame["event_year"] = event
        elif typ == "which":
            frame["y"] = (frame.task == domain).astype(int)
            frame["event_year"] = frame.year
        else:
            if key in CONDITIONAL:
                frame["event_year"] = frame.year
            if key == "degree_doctor":
                frame["y"] = (frame.value == 2).astype(int)
            elif key == "degree_high":
                frame["y"] = (frame.value >= 1).astype(int)
            else:
                frame["y"] = frame.value
        by = frame.date // 10000
        frame["block"] = frame.get("event_year", by)
        frame["age"] = frame.block - by - 1 if "event_year" in frame else 0
        cols = [
            "uid",
            "date",
            "sex",
            "region",
            "multi",
            "age",
            "block",
            "band",
            "fold",
            "y",
        ]
        if "event_year" in frame:
            cols.append("event_year")
        view = frame[cols].sort_values(["block", "uid"], ignore_index=True)
        ensure(
            view.uid.is_unique
            and view.y.isin([0, 1]).all()
            and (view.block // 5 * 5 == view.band).all(),
            "事件資格衝突",
        )
        yield key, count, view
