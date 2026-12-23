"""日級現代職業樣本。使用預先鎖定的結構化職稱 ID，不接收自由文字。"""

from collections import Counter, defaultdict
from datetime import date, timedelta
from functools import cache
import gzip
import hashlib
import json
import random
import re
import time
import pandas as pd
from lxml import etree

from .common import ROOT, RAW, anonymize, archive, compress, get_bytes, store
from .wikidata import ENDPOINT

PLAN = json.loads((ROOT / "configs/occupation_plan.json").read_bytes())
DOMAIN = {f"Q{q}": j for j, items in enumerate(PLAN["domains"].values()) for q in items}
LABELS = list(PLAN["domains"])


@cache
def grid(y):
    start = date(y, 1, 2)
    days = (date(y + 1, 1, 1) - start).days
    n = PLAN["dates_per_year"]
    rng = random.Random(PLAN["seed"] + y)
    return {
        start + timedelta(days=rng.randrange(i * days // n, (i + 1) * days // n))
        for i in range(n)
    }


def query(days):
    values = " ".join(f'"{d}T00:00:00Z"^^xsd:dateTime' for d in days)
    return (
        """SELECT ?p ?dob ?bp ?sex ?area ?job WHERE {
 hint:Query hint:optimizer "None" .
 VALUES ?dob { """
        + values
        + """ }
 ?p wdt:P569 ?dob ; wdt:P31 wd:Q5 ; wdt:P21 ?sex ; wdt:P27 ?area ; p:P569 ?bs .
 ?bs a wikibase:BestRank ; psv:P569 ?bv .
 ?bv wikibase:timePrecision ?bp .
 FILTER(?bp=11)
 ?bv wikibase:timeCalendarModel wd:Q1985727 ; wikibase:timeValue ?dob2 .
 FILTER(?dob=?dob2)
 ?p wdt:P106 ?job .
}"""
    )


def parse(blob, days):
    root = etree.fromstring(
        blob, parser=etree.XMLParser(resolve_entities=False, no_network=True)
    )
    rows = set()
    for r in root.findall(".//{*}result"):
        rec = {v.get("name"): v[0].text.split("/")[-1] for v in r}
        d = date.fromisoformat(rec["dob"][:10])
        if d not in days or rec["bp"] != "11" or not re.fullmatch(r"Q[0-9]+", rec["p"]):
            raise ValueError("精度或實體不符")
        rows.add(
            (
                anonymize("wikidata", rec["p"]),
                d.isoformat(),
                rec["sex"],
                rec["area"],
                DOMAIN.get(rec["job"], -1),
            )
        )
    if not rows:
        raise ValueError("無查詢結果")
    return sorted(rows)


def retrieve(y, offline):
    days = sorted(grid(y) | {date(y, 1, i) for i in range(1, PLAN["jan_probe"] + 1)})
    key = hashlib.sha256(query(days).encode()).hexdigest()[:12]
    p = RAW / "occupations" / f"{y}-{key}.json.gz"
    if not p.exists() and not offline:
        rows = set()
        for start in range(0, len(days), 11):
            sub = days[start : start + 11]
            blob = get_bytes(ENDPOINT, params={"query": query(sub)}, limit=22_000_000)
            rows.update(parse(blob, set(sub)))
            time.sleep(1.5)
        store(p, compress(sorted(rows)))
    return p


def collect(offline=False):
    blobs = {}
    for y in range(PLAN["start"], PLAN["end"] + 1):
        try:
            p = retrieve(y, offline)
            blobs[p.name] = gzip.decompress(p.read_bytes())
            print(y, len(json.loads(blobs[p.name])), flush=True)
        except Exception as e:
            print(
                "失敗",
                y,
                type(e).__name__,
                getattr(getattr(e, "response", None), "status_code", None),
                flush=True,
            )
    if len(blobs) != PLAN["end"] - PLAN["start"] + 1:
        raise ValueError("現代職業樣本年份不完整")
    archive("occupation", blobs)


def clean():
    data = defaultdict(list)
    for y in range(PLAN["start"], PLAN["end"] + 1):
        for k, *rec in json.loads(gzip.decompress(retrieve(y, True).read_bytes())):
            data[k].append(rec)
    flags = Counter()
    jan = Counter()
    rows = []
    for uid, records in sorted(data.items()):
        births, sexes, places, roles = map(set, zip(*records))
        if len(births) != 1 or len(sexes) != 1:
            flags["conflicting_values"] += 1
            continue
        b = date.fromisoformat(next(iter(births)))
        roles.discard(-1)
        if len(roles) != 1:
            flags["multiple_roles" if roles else "unmatched"] += 1
            continue
        if b.month == 1 and b.day <= 10:
            jan[b.day] += 1
        if b.month == 1 and b.day == 1:
            flags["purged_jan1"] += 1
            continue
        if b not in grid(b.year):
            flags["extra_probe"] += 1
            continue
        role = roles.pop()
        sex = {"Q6581097": 1, "Q6581072": 2}.get(next(iter(sexes)), 0)
        region = min(
            (int(r[1:]) for r in places if re.fullmatch("Q[0-9]+", r)), default=0
        )
        rows.append(
            dict(
                uid=uid,
                date=int(b.strftime("%Y%m%d")),
                sex=sex,
                region=region,
                multi=int(len(places) > 1),
                age=0,
                role=role,
                y=int(role == 0),
            )
        )
    mean = sum(jan[i] for i in range(2, 11)) / 9
    return pd.DataFrame(rows), dict(
        unique=len(data),
        dropped=dict(flags),
        valid=len(rows),
        jan_1_to_10=[jan[i] for i in range(1, 11)],
        jan_baseline=mean,
        jan_ratio=jan[1] / mean,
        precision=11,
    )


if __name__ == "__main__":
    collect()
