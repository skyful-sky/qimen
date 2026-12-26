"""慢速逐條參照。直接查十神、上游大運及支合沖，獨立檢查向量化欄位次序與符號。"""

from datetime import datetime, time
from itertools import product

from ..calendar import GAN, ZHI, pillars
from .almanac import CYCLE, luck_pillar
from .bazi import HIDDEN, SUPPORT, TEN, relations
from .domain_clock import HOUSES, TAGS
from .domain_rules import book
from .moments import asdate
from .ziwei_features import lunar_year

GROUP = {
    "偏财": "財",
    "正财": "財",
    "正印": "印",
    "偏印": "印",
    "正官": "官",
    "七杀": "官",
    "伤官": "傷",
    "食神": "食",
    "比肩": "比",
    "劫财": "比",
}


def reference(day, hour, sex, year, chart):
    y, m, d, _ = pillars(datetime.combine(asdate(day), time(hour * 2)))
    active = {}
    ten = lambda s: TEN[d[0] + s]
    gods = [
        ten(v) for v in [y[0], m[0], HIDDEN[y[1]][0], HIDDEN[m[1]][0], HIDDEN[d[1]][0]]
    ]
    n = sum(v in SUPPORT for v in gods) + 2 * (gods[3] in SUPPORT)
    strength = "強" if n >= 4 else "弱"
    beneficial = "比印" if strength == "弱" else "財官食傷"
    active["BA", strength] = 1
    for g in map(GROUP.get, gods):
        active["BU", g] = 1
        active["BA", strength + g] = 1 if g in beneficial else -1
    if year:
        luck = luck_pillar(day, hour, sex, year)
        annual = CYCLE[(year - 4) % 60]
        for fam, label, guest in [("BL", "運", luck), ("BY", "歲", annual)]:
            if not guest:
                continue
            g = GROUP[ten(guest[0])]
            sign = 1 if g in beneficial else -1
            active[fam, "干" + g] = 1
            active[fam, strength + g + "見"] = sign
            for host, name in [(d, "日"), (m, "月")]:
                for key in relations(guest, host):
                    if key not in ("支合", "支沖"):
                        continue
                    relation = 1 if key == "支合" else -1
                    active[fam, strength + g + name + key[1]] = sign * relation
                    active["BC", label + name + key[1]] = relation
        for h, a, b in product("日月", "合沖", "合沖"):
            if ("BC", "運" + h + a) in active and ("BC", "歲" + h + b) in active:
                active["BC", h + a + b] = active["BC", "歲" + h + b]
    a = list(map(int, chart))
    age = year - lunar_year(day) + 1

    def fly(stem):
        return a[142 + 4 * stem : 146 + 4 * stem]

    for which, start in [("T", 0), ("F", 65)]:
        q = a[start : start + 65]
        limit = next(
            (b for b, v in enumerate(q[12:24]) if year and v <= age <= v + 9), None
        )
        for j, h in enumerate(HOUSES):
            branch = q[j]
            for flag, tag in zip(
                (q[28 + j], q[40 + j], branch == q[64], not q[52 + j]),
                "吉煞身空",
                strict=True,
            ):
                if flag:
                    active[which + "P", h + tag] = 1
            for i, tag in enumerate(TAGS):
                if q[24 + i] == branch:
                    active[which + "N", h + tag] = 1
                if which == "F":
                    if fly(a[130 + branch])[i] == branch:
                        active["FS", h + tag] = 1
                    if year and fly(GAN.index(annual[0]))[i] == branch:
                        active["FY", h + tag] = 1
                    if limit is not None and fly(a[130 + limit])[i] == branch:
                        active["FL", h + tag] = 1
                else:
                    if year and (ZHI.index(annual[1]) - q[24 + i]) % 12 == j:
                        active["TY", h + tag] = 1
                    if limit is not None and (limit - q[24 + i]) % 12 == j:
                        active["TL", h + tag] = 1
    return book().vector(active)
