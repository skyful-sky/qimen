"""日格抽樣、白名單與年精度驗證。只在記憶體中處理未去識別之 WDQS XML。"""

from __future__ import annotations

import gzip
import hashlib
import json
import random
import re
import time
from datetime import date, timedelta

import requests
from lxml import etree

from ..data import occupations
from ..data.common import HEADERS, RAW, ROOT, anonymize, stable_bytes, store

CONFIG = json.loads((ROOT / "configs/domains_sampling.json").read_bytes())
OUT = RAW / "life_panels"
LOCK = ROOT / "configs/domains_data.lock.json"
YEARS = range(CONFIG["birth"][0], CONFIG["birth"][1] + 1)
# 對照代碼。其他屬性值無需識別實體。
KEEP = {512, 1196, 1050, 509, 793}


def days(year):
    if year not in YEARS:
        raise ValueError("出生年超出範圍")
    begin = date(year, 1, 11)
    excluded = occupations.grid(year) if 1920 <= year <= 1980 else set()
    values = [
        begin + timedelta(days=i) for i in range((date(year + 1, 1, 1) - begin).days)
    ]
    return sorted(
        random.Random(CONFIG["seed"] + year).sample(
            [x for x in values if x not in excluded], CONFIG["annual_dates"]
        )
    )


def query(values, counts=False):
    times = " ".join(f'"{d}T00:00:00Z"^^xsd:dateTime' for d in values)
    select = (
        "SELECT ?dob (COUNT(DISTINCT ?p) AS ?n)"
        if counts
        else "SELECT ?p ?dob ?bp ?sex ?area ?pr ?value ?y0 ?yp0 ?y1 ?yp1 ?cause ?point ?pp ?degree ?cy ?cp ?dy ?dp ?single ?nation ?currency"
    )
    q = (
        select
        + """ WHERE {
 hint:Query hint:optimizer "None" .
 VALUES ?dob { """
        + times
        + """ }
 ?p wdt:P569 ?dob ; wdt:P31 wd:Q5 ; wdt:P21 ?sex ; wdt:P27 ?area ; p:P569 ?bs .
 ?bs a wikibase:BestRank ; psv:P569 ?bv .
 ?bv wikibase:timePrecision ?bp ; wikibase:timeCalendarModel wd:Q1985727 ; wikibase:timeValue ?dt .
 FILTER(?bp=11 && ?dob=?dt)
"""
    )
    if counts:
        return q + "} GROUP BY ?dob"
    props = " ".join(f"(p:P{i} ps:P{i})" for i in CONFIG["properties"])
    return (
        q
        + """ VALUES (?pr ?pprop) { """
        + props
        + """ }
 ?p ?pr ?st .
 ?st a wikibase:BestRank .
 OPTIONAL { ?st ?pprop ?value }
 OPTIONAL { ?st a wdno:P26 . BIND(1 AS ?single) }
 OPTIONAL { ?st pqv:P580 ?start . ?start wikibase:timeValue ?y0 ; wikibase:timePrecision ?yp0 ; wikibase:timeCalendarModel wd:Q1985727 . }
 OPTIONAL { ?st pqv:P582 ?end . ?end wikibase:timeValue ?y1 ; wikibase:timePrecision ?yp1 ; wikibase:timeCalendarModel wd:Q1985727 . }
 OPTIONAL { ?st pq:P1534 ?cause }
 OPTIONAL { ?st pqv:P585 ?when . ?when wikibase:timeValue ?point ; wikibase:timePrecision ?pp ; wikibase:timeCalendarModel wd:Q1985727 . }
 OPTIONAL { ?st pq:P512 ?degree }
 OPTIONAL { ?st ps:P40 ?child . ?child p:P569 ?cb . ?cb a wikibase:BestRank ; psv:P569 ?born . ?born wikibase:timeValue ?cy ; wikibase:timePrecision ?cp ; wikibase:timeCalendarModel wd:Q1985727 . }
 OPTIONAL { ?st psv:P570 ?death . ?death wikibase:timeValue ?dy ; wikibase:timePrecision ?dp ; wikibase:timeCalendarModel wd:Q1985727 . }
 OPTIONAL { ?st ps:P551 ?place . ?place wdt:P17 ?nation }
 OPTIONAL { ?st psv:P2218 ?money . ?money wikibase:quantityUnit ?currency }
}"""
    )


def qid(t):
    return int(t[1:]) if t and re.fullmatch(r"Q\d+", t) else 0


def year(r, key, precision):
    v = r.get(key, "")
    if r.get(precision) in ("9", "10", "11", "12", "13", "14") and re.match(
        r"\d{4}-", v
    ):
        y = int(v[:4])
        if 1920 <= y <= CONFIG["latest_event"]:
            return y
    return 0


def clean(r, allowed):
    dob = date.fromisoformat(r["dob"][:10])
    if (
        r["bp"] != "11"
        or dob not in allowed
        or dob.month == 1
        and dob.day <= 10
        or not qid(r["p"])
    ):
        raise ValueError("非抽樣日期或生日精度不符")
    pr = int(r["pr"][1:])
    v = r.get("value", "")
    if pr not in CONFIG["properties"]:
        raise ValueError("未登記屬性")
    if pr in KEEP:
        category = qid(v)
    elif pr == 1971 and re.fullmatch(r"\+?\d+(\.0+)?", v):
        category = 1 + min(2, int(float(v)))  # 一為明記零名
    elif pr == 2218:
        category = (
            int(float(v))
            if qid(r.get("currency")) == 4917 and re.fullmatch(r"\+?\d+(?:\.\d+)?", v)
            else 0
        )
    elif pr == 26 and r.get("single") == "1":
        category = -1
    else:
        category = int(bool(qid(v))) if pr != 570 else 1
    base = (
        anonymize("wikidata", r["p"]),
        int(dob.strftime("%Y%m%d")),
        {"Q6581097": 1, "Q6581072": 2}.get(r["sex"], 0),
        qid(r.get("area")),
    )
    attributes = (
        pr,
        category,
        year(r, "y0", "yp0"),
        year(r, "y1", "yp1"),
        year(r, "point", "pp"),
        qid(r.get("cause")),
        qid(r.get("degree")),
        year(r, "cy", "cp"),
        year(r, "dy", "dp"),
        qid(r.get("nation")),
    )
    return (*base, *attributes)


def parse(raw, values, counts=False):
    doc = etree.fromstring(
        raw, parser=etree.XMLParser(resolve_entities=False, no_network=True)
    )
    if doc.tag != "{http://www.w3.org/2005/sparql-results#}sparql":
        raise ValueError("不是完整的 WDQS 回應")
    allowed = set(values)
    out = set()
    for e in doc.findall(".//{*}result"):
        r = {
            v.get("name"): v[0].text.rsplit("/", 1)[-1]
            for v in e
            if len(v) and v[0].text
        }
        if counts:
            d = date.fromisoformat(r["dob"][:10])
            if d not in allowed or not r["n"].isdigit():
                raise ValueError("一月探測日期不符")
            out.add((int(d.strftime("%Y%m%d")), int(r["n"])))
        else:
            out.add(clean(r, allowed))
    if not out:
        raise ValueError("空回應")
    return sorted(out)


def request(ds, counts=False):
    for attempt in range(3):
        start = time.monotonic()
        try:
            with requests.get(
                CONFIG["source"],
                params={"query": query(ds, counts)},
                headers=HEADERS,
                timeout=(15, 95),
                stream=True,
            ) as r:
                if r.status_code == 429:
                    x = r.headers.get("Retry-After", "60")
                    print("限流 HTTP 429", ds[0].year, flush=True)
                    time.sleep(int(x) if x.isdigit() else 60)
                    continue
                r.raise_for_status()
                raw = r.raw.read(25_000_001, decode_content=True)
                if len(raw) > 25_000_000:
                    raise ValueError("回應超限")
                return parse(raw, ds, counts)
        except (
            requests.RequestException,
            OSError,
            ValueError,
            etree.XMLSyntaxError,
        ) as exc:
            status = getattr(getattr(exc, "response", None), "status_code", None)
            print(
                "請求失敗", ds[0].year, len(ds), type(exc).__name__, status, flush=True
            )
            if status in (400, 401, 403, 404):
                raise RuntimeError(f"WDQS HTTP {status}") from None
            if len(ds) > 2 and (status in (414, 502, 503, 504) or attempt >= 1):
                m = len(ds) // 2
                return request(ds[:m], counts) + request(ds[m:], counts)
            time.sleep(5 * (attempt + 1))
        finally:
            time.sleep(min(12, max(1.5, 0.7 * (time.monotonic() - start))))
    raise RuntimeError("WDQS 未取得完整批次")


def path(ds, probe):
    key = hashlib.sha256(query(ds, probe).encode()).hexdigest()[:16]
    return OUT / f"{ds[0].year}-{key}.json.gz"


def chunks(y):
    grid = days(y)
    step = CONFIG["chunk"]
    for i in range(0, len(grid), step):
        yield grid[i : i + step], False
    yield [date(y, 1, i) for i in range(1, 11)], True


def collect(offline=False):
    hashes = {}
    for y in YEARS:
        for ds, probe in chunks(y):
            p = path(ds, probe)
            if not p.exists() and not offline:
                rows = request(ds, probe)
                store(p, gzip.compress(stable_bytes(sorted(set(rows))), mtime=0))
            blob = gzip.decompress(p.read_bytes())
            hashes[p.name] = hashlib.sha256(blob).hexdigest()
        print("完成", y, flush=True)
    if LOCK.exists():
        if json.loads(LOCK.read_bytes()) != hashes:
            raise ValueError("上游已變，不能覆蓋登記版本")
    else:
        store(LOCK, stable_bytes(hashes) + b"\n")


if __name__ == "__main__":
    collect()
