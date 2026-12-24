"""天紀、三合、宮干四化分開計算。大限只用事前給定的年。"""

from functools import lru_cache

from lunar_python import Solar

from ..calendar import GAN, ZHI
from ..ziwei import sanhe
from .catalog import LIFE, SANHE
from .moments import asdate

# 對應鎖定的十干四化表，每一行依序為祿、權、科、忌。
SIHUA = (
    ("廉貞", "破軍", "武曲", "太陽"),
    ("天機", "天梁", "紫微", "太陰"),
    ("天同", "天機", "文昌", "廉貞"),
    ("太陰", "天同", "天機", "巨門"),
    ("貪狼", "太陰", "右弼", "天機"),
    ("武曲", "貪狼", "天梁", "文曲"),
    ("太陽", "武曲", "太陰", "天同"),
    ("巨門", "太陽", "文曲", "文昌"),
    ("天梁", "紫微", "左輔", "武曲"),
    ("破軍", "巨門", "太陰", "貪狼"),
)


@lru_cache(maxsize=65000)
def lunar_year(day):
    t = asdate(day)
    return Solar.fromYmd(t.year, t.month, t.day).getLunar().getYear()


def tianji(raw):
    patterns, notes = raw
    return {**{("TJ", n): 1 for n in patterns}, **{("NT", str(i)): 1 for i in notes}}


def flight(chart, age=0, year=0):
    if bool(age) != bool(year):
        raise ValueError("流年與虛歲必須同時給定")
    palaces = chart["palaces"]
    house = {p["name"]: b for b, p in palaces.items()}
    stars = {s: b for b, p in palaces.items() for s in p["stars"] if s in SANHE}
    if len(stars) != len(SANHE) or len(house) != 12:
        raise ValueError("紫微星宮版本有異")
    out = {}
    for h in ("命宮", "官祿", "財帛", "遷移"):
        for s in palaces[house[h]]["stars"]:
            if s in SANHE:
                out["SH", s] = 1
    for p in ("命宮", "官祿"):
        if palaces[house[p]]["is_body"]:
            out["SH", p] = 1
    for p in LIFE:
        branch = house[p]
        mut = SIHUA[GAN.index(palaces[branch]["stem"])]
        for star, tag in zip(mut, "祿權科忌", strict=True):
            if stars[star] == branch:
                out["FX", p + tag] = 1
        dest = stars[mut[-1]]
        if dest == ZHI[(ZHI.index(branch) + 6) % 12]:
            out["FX", p + "沖"] = 1
        if p != "命宮" and dest == house["命宮"]:
            out["FX", p + "入"] = 1
    if year:
        years = SIHUA[(year - 4) % 10]
        limits = [
            SIHUA[GAN.index(p["stem"])]
            for p in palaces.values()
            if p["ages"][0] <= age <= p["ages"][1]
        ]
        if len(limits) > 1:
            raise ValueError("複數大限")
        for prefix, mut in [("歲", years)] + [("限", l) for l in limits]:
            for p in ("命宮", "疾厄"):
                for i, tag in ((0, "祿"), (3, "忌")):
                    if stars[mut[i]] == house[p]:
                        out["FX", prefix + p + tag] = 1
        if limits and limits[0][-1] == years[-1]:
            out["FX", "雙忌"] = 1
    return out


def mainstream(key, year):
    day, hour, sex, policy = key
    c = sanhe(
        asdate(day), hour, "male" if sex == 1 else "female", fix_leap=policy == "split"
    )
    return flight(c, year - lunar_year(day) + 1 if year else 0, year)
