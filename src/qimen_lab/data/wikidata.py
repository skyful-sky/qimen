"""Wikidata 最佳位階生日與忌日。每年等距分層取樣，不請求人名及描述。"""

from datetime import date, timedelta
import gzip
import hashlib
import json
import random
import re
import time

from lxml import etree

from .common import RAW, CONFIG, SEED, anonymize, compress, get_bytes, store, archive

ENDPOINT = "https://query.wikidata.org/sparql"
SPEC = CONFIG["wikidata"]


def grid(year):
    first = date(year, 1, 2)
    n = (date(year + 1, 1, 1) - first).days
    rng = random.Random(SEED + year)
    k = SPEC["dates_per_year"]
    return {
        first + timedelta(days=rng.randrange(i * n // k, (i + 1) * n // k))
        for i in range(k)
    }


def dates(year):
    return sorted(
        grid(year) | {date(year, 1, d) for d in range(1, SPEC["jan_probe"] + 1)}
    )


def query(days):
    values = " ".join(f'"{d}T00:00:00Z"^^xsd:dateTime' for d in days)
    return (
        """SELECT ?p ?dob ?bp ?dod ?dp ?sex ?area WHERE {
 hint:Query hint:optimizer "None" .
 VALUES ?dob { """
        + values
        + """ }
 ?p wdt:P569 ?dob .
 ?p wdt:P570 ?dod .
 ?p wdt:P31 wd:Q5 .
 ?p wdt:P21 ?sex .
 ?p wdt:P27 ?area .
 ?p p:P569 ?bs .
 ?bs a wikibase:BestRank ; psv:P569 ?bv .
 ?bv wikibase:timePrecision ?bp .
 FILTER(?bp=11)
 ?bv wikibase:timeCalendarModel wd:Q1985727 ; wikibase:timeValue ?dob2 .
 FILTER(?dob=?dob2)
 ?p p:P570 ?ds .
 ?ds a wikibase:BestRank ; psv:P570 ?dv .
 ?dv wikibase:timePrecision ?dp .
 FILTER(?dp=11)
 ?dv wikibase:timeCalendarModel wd:Q1985727 ; wikibase:timeValue ?dod2 .
 FILTER(?dod=?dod2)
}"""
    )


def parse(raw, days):
    root = etree.fromstring(
        raw, parser=etree.XMLParser(resolve_entities=False, no_network=True)
    )
    rows = set()
    for r in root.findall(".//{*}result"):
        rec = {node.get("name"): node[0].text.split("/")[-1] for node in r}
        if rec["bp"] != "11" or rec["dp"] != "11":
            raise ValueError("日期精度不符")
        d = date.fromisoformat(rec["dob"][:10])
        if d not in days or not re.fullmatch("Q[0-9]+", rec["p"]):
            raise ValueError("來源超出抽樣框")
        rows.add(
            (
                anonymize("wikidata", rec["p"]),
                d.isoformat(),
                rec["dod"][:10],
                rec["sex"],
                rec["area"],
            )
        )
    if not rows:
        raise ValueError("空查詢")
    return sorted(rows)


def retrieve(year, offline=False):
    daylist = dates(year)
    key = hashlib.sha256(query(daylist).encode()).hexdigest()[:12]
    path = RAW / "wikidata" / f"{year}-{key}.json.gz"
    if not path.exists() and not offline:
        rows = []
        # 分塊控制網址長度及 WDQS 壓力，全程單線程。
        for chunk in (daylist[:31], daylist[31:]):
            if not chunk:
                continue
            blob = get_bytes(ENDPOINT, params={"query": query(chunk)}, limit=22_000_000)
            rows.extend(parse(blob, set(chunk)))
            time.sleep(1.5)
        store(path, compress(sorted(rows)))
    return path


def collect(offline=False):
    blobs = {}
    for y in range(SPEC["start"], SPEC["end"] + 1):
        try:
            p = retrieve(y, offline)
            blobs[p.name] = gzip.decompress(p.read_bytes())
            print(y, len(json.loads(blobs[p.name])), flush=True)
        except Exception as exc:
            print("失敗", y, type(exc).__name__, str(exc)[:135], flush=True)
    if len(blobs) != SPEC["end"] - SPEC["start"] + 1:
        raise RuntimeError("抽樣年份未完整")
    archive("wikidata", blobs)


if __name__ == "__main__":
    collect()
