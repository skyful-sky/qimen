"""命理來源去識別與排錯。保留出生時點，絕不向模型提供死亡日期或職業名稱。"""

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from functools import cache
import gzip
import json
import re
import pandas as pd

from ..organizer import sanitize
from .common import RAW, ROOT, anonymize
from . import wikidata as wd


def _day(day):
    return day.year * 10000 + day.month * 100 + day.day


ANNUAL = json.loads((ROOT / "configs/annual_plan.json").read_bytes())


def landmark(year):
    for i, (begin, end) in enumerate(ANNUAL["fold_birth_ranges"]):
        if begin <= year <= end:
            last = min(end, begin + 3 * ((year - begin) // 3) + 2)
            return last + ANNUAL["offset_years"], i - 1
    raise ValueError("年界無效")


def annual():
    return wikidata(annual_risk=True)


def wikidata(annual_risk=False):
    rows = defaultdict(list)
    for y in range(wd.SPEC["start"], wd.SPEC["end"] + 1):
        for uid, *r in json.loads(gzip.decompress(wd.retrieve(y, True).read_bytes())):
            rows[uid].append(tuple(r))
    flags = Counter()
    jan = Counter()
    out = []
    grids = cache(wd.grid)
    for uid, recs in sorted(rows.items()):
        births, deaths, sexes, regions = map(set, zip(*recs))
        if len(births) != 1 or len(deaths) != 1 or len(sexes) != 1:
            flags["conflicting_values"] += 1
            continue
        try:
            b = date.fromisoformat(next(iter(births)))
            d = date.fromisoformat(next(iter(deaths)))
        except ValueError:
            flags["invalid_date"] += 1
            continue
        age = d.year - b.year - int((d.month, d.day) < (b.month, b.day))
        if not 0 <= age <= 105:
            flags["invalid_age"] += 1
            continue
        if b.month == 1 and b.day <= 10:
            jan[b.day] += 1
        if b.month == 1 and b.day == 1:
            flags["purged_jan1"] += 1
            continue
        if b not in grids(b.year):
            flags["extra_probe"] += 1
            continue
        sex = {"Q6581097": 1, "Q6581072": 2}.get(next(iter(sexes)), 0)
        # P27 為國籍代理，不從死亡地或文字推測出生地。保留多國籍旗標。
        region = min(
            (int(r[1:]) for r in regions if re.fullmatch("Q[0-9]+", r)), default=0
        )
        fields = dict(age=60, y=int(age < 60))
        if annual_risk:
            event_year, _ = landmark(b.year)
            if d.year < event_year:
                flags["not_at_risk"] += 1
                continue
            fields = dict(
                age=event_year - b.year - 1,
                event_year=event_year,
                y=int(d.year == event_year),
            )
        out.append(
            dict(
                uid=uid,
                date=_day(b),
                sex=sex,
                region=region,
                multi=int(len(regions) > 1),
                **fields,
            )
        )
    mean = sum(jan[i] for i in range(2, 11)) / 9
    return pd.DataFrame(out), dict(
        unique=len(rows),
        valid=len(out),
        dropped=dict(flags),
        jan_1_to_10=[jan[i] for i in range(1, 11)],
        jan_baseline=mean,
        jan_ratio=jan[1] / mean,
        precision=11,
    )


def coordinate(s):
    m = re.fullmatch(r"\s*(\d+)\s*([NSEW])\s*(\d+)\s*", s)
    if not m or int(m[3]) >= 60:
        raise ValueError("經緯度分鐘值異常")
    value = int(m[1]) + int(m[3]) / 60
    if value > (90 if m[2] in "NS" else 180):
        raise ValueError("座標超界")
    return (-1 if m[2] in "SW" else 1) * value


def cura():
    data = {}
    seen = Counter()
    flags = Counter()
    periods = []
    for v in range(1, 7):
        raw = (RAW / f"cura/A{v}.html").read_bytes()
        lines = sanitize(raw).find("pre").get_text().splitlines()
        years = []
        for line in lines:
            if not re.match(r"^\s*\d+\t", line):
                continue
            num, nation, *fields = line.split("\t")[:11]
            index = (v, int(num))
            seen[v] += 1
            try:
                d, m, year, h, mi, sec, tz = map(int, fields[:7])
                if tz not in (0, -1):
                    raise ValueError
                t = datetime(
                    year, m, d, h, mi, sec, tzinfo=timezone(timedelta(hours=-tz))
                )
                lat, lon = map(coordinate, fields[-2:])
                if not (32 < lat < 62 and -11 < lon < 25):
                    raise ValueError
            except ValueError:
                flags["bad_time_or_location"] += 1
                continue
            rec = dict(
                date=_day(t),
                ts=int(t.timestamp()),
                offset=-tz * 60,
                lat=lat,
                lon=lon,
                region="FBINGS".index(nation) + 1,
                sex=0,
                age=0,
                y=int(v in (4, 6) or (v == 5 and index[1] <= 1409)),
            )
            if index in data:
                if data[index] != rec:
                    raise ValueError("卷內編號衝突")
                flags["reprinted_example"] += 1
            data[index] = rec
            years.append(year)
        periods.append((min(years), max(years)))
    lo = max(a for a, _ in periods)
    hi = min(b for _, b in periods)
    groups = defaultdict(list)
    for r in data.values():
        groups[r["ts"], r["region"], r["lat"], r["lon"]].append(r)
    rows = []
    for key, grp in sorted(groups.items()):
        # 同一時間地點的跨卷紀錄可能為重複或雙胞胎。類別衝突者整組不納入。
        if len({r["y"] for r in grp}) > 1:
            flags["discordant_group_rows"] += len(grp)
            continue
        flags["duplicate_rows"] += len(grp) - 1
        r = grp[0]
        if not lo <= r["date"] // 10000 <= hi:
            flags["outside_common_period"] += 1
            continue
        rows.append(dict(uid=anonymize("cura", key), **r))
    return pd.DataFrame(rows), dict(
        source_rows=sum(seen.values()),
        volumes=dict(seen),
        archive_unique=len(data),
        unique_groups=len(groups),
        overlap=[lo, hi],
        valid=len(rows),
        dropped=dict(flags),
    )


def east_asian():
    d = pd.read_csv(
        RAW / "east_asian/data.csv",
        usecols=["id", "birth_date", "gender", "region", "category"],
    )
    n = len(d)
    d = d[~d.id.duplicated(keep=False)].dropna()
    birth = pd.to_datetime(d.birth_date, format="%Y-%m-%d", errors="raise")
    sex = d.gender.map({"female": 2, "male": 1}).fillna(0)
    regions = [
        "other",
        "greater_china_hktw",
        "korea",
        "japan",
        "china_mainland",
        "north_america",
        "sea",
    ]
    a = pd.DataFrame(
        dict(
            uid=d.id.map(lambda v: anonymize("east_asian", v)),
            date=birth.dt.strftime("%Y%m%d").astype(int),
            region=d.region.map(regions.index),
            sex=sex.astype(int),
            age=0,
            y=d.category.isin(["arts", "entertainment"]).astype(int),
        )
    )
    return a, dict(source=n, valid=len(a), excluded=n - len(a))


def admissible_adb_event(rating, birth, event, lat, lon, kind, relation):
    """授權資料的入口條件，日期必須用同一時區。未知親屬關係不得轉作本人死亡。"""
    if (
        rating not in ("AA", "A")
        or not (-90 <= lat <= 90 and -180 <= lon <= 180)
        or (lat, lon) == (0, 0)
    ):
        return False
    if abs(event - birth) <= timedelta(days=1.5):
        return False
    return kind != "death" or (relation == "self" and event > birth)
