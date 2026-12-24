"""單張盤的三值判準。只收曆法運算結果，沒有戰績、地震識別碼或報價。"""

from functools import lru_cache

from .. import liuren, liuyao
from .. import meihua as mh
from ..calendar import ZHI
from ..natal.almanac import CYCLE
from .catalog import REL
from .clocks import general
from .plates import PHASE, RING, daily, edge, instrument, layout, rotate


def contrast(d, f, a, b):
    if a != b:
        d[f, a] = 1
        d[f, b] = -1


@lru_cache(maxsize=75000)
def hour(sign, ju, host, guest):
    p = rotate(sign, ju, guest)
    h, g = p.position(host), p.position(guest)
    d = {("QR", REL[mh.relative(PHASE[RING[h]], PHASE[RING[g]])]): 1}
    hg = instrument(host) + p.earth[RING[h]]
    gg = instrument(guest) + p.earth[RING[g]]
    contrast(d, "QG", hg, gg)
    for kind, values in (("門", p.door), ("星", p.star), ("神", p.god)):
        contrast(d, "QP", kind + values[h], kind + values[g])
    tiger = [i for i, k in enumerate(RING) if p.sky[i] == "辛" and p.earth[k] == "乙"]
    for key, flag in (
        ("五不遇時", (guest - host) % 10 == 6),
        ("白虎猖狂", bool(tiger)),
        ("星伏吟", p.star_rot == 0),
        ("星反吟", p.star_rot == 4),
        ("門伏吟", p.gate_rot == 0),
        ("門反吟", p.gate_rot == 4),
        ("主宮死驚傷", p.door[h] in "死驚傷"),
        ("值符同宮白虎格", any(p.god[i] == "值符" for i in tiger)),
    ):
        if flag:
            d["QH", key] = 1
    return d


@lru_cache(maxsize=120)
def day_rules(yang, j):
    # 戊己取寄宮艮坤，十二支按後天方位。
    h = (3, 4, 9, 9, 8, 2, 7, 6, 1, 1)[j % 10]
    g = (1, 8, 8, 3, 4, 4, 9, 2, 2, 7, 6, 6)[j % 12]
    star, door = daily(yang, j)
    d = {}
    contrast(d, "QD", star[h - 1], star[g - 1])
    contrast(d, "QD", door[edge(h)] + "門", door[edge(g)] + "門")
    return d


def empty(j, z):
    return (z - j // 10 * 10) % 12 >= 10


@lru_cache(maxsize=8640)
def liuren_facts(j, hour_zhi, month_general):
    x = liuren.cast(CYCLE[j], hour_zhi, month_general)
    d = {("LK", x.group): 1}
    if x.kind != x.group:
        d["LK", x.kind] = 1
    top = [ZHI.index(v[0]) for v in x.lessons]
    elem = liuren.ELEMENT
    god = x.generals
    contrast(d, "LG", god[top[0]], god[top[2]])
    d["LL", REL[(elem[top[2]] - elem[top[0]]) % 5]] = 1
    for i, (a, b) in enumerate(x.lessons):
        below = j % 10 // 2 if i == 0 else elem[ZHI.index(b)]
        diff = (elem[top[i]] - below) % 5
        if diff in (2, 3):
            d["LL", "一二三四"[i] + ("下賊上" if diff == 2 else "上克下")] = 1
    u, v, w = tr = [ZHI.index(k) for k in x.transmissions]
    for i, z in zip("初中末", tr, strict=True):
        d["LT", i + god[z]] = 1
    chain = ((elem[v] - elem[u]) % 5, (elem[w] - elem[v]) % 5)
    entering = (j % 10 // 2 - elem[u]) % 5
    for k, f in (
        ("初末沖", (u - w) % 12 == 6),
        ("三傳遞生", chain == (1, 1)),
        ("三傳遞克", chain == (2, 2)),
        ("初傳空亡", empty(j, u)),
        ("初傳克干", entering == 2),
        ("初傳生干", entering == 1),
    ):
        if f:
            d["LT", k] = 1
    return d


@lru_cache(maxsize=28000)
def plum(main, moving, season):
    x = mh.cast(main, moving, season)
    facts = {}
    for label, n in zip(
        "本互變錯綜", (x.main, x.inner, x.changed, x.opposite, x.reversed), strict=True
    ):
        a, b = mh.split(n)
        if x.moving > 3:
            a, b = b, a
        facts["MH", label + REL[mh.relative(mh.GUA_ELEMENT[a], mh.GUA_ELEMENT[b])]] = 1
    contrast(facts, "MS", x.body_season, x.use_season)
    facts["MS", str(x.moving)] = 1
    return facts


@lru_cache(maxsize=25000)
def lines(main, moving, j, month):
    d = {}
    f = liuyao.chart(main, CYCLE[j][0], (moving,))
    a, b = (f["lines"][f[k] - 1] for k in ("subject", "object"))
    for key in ("kin", "spirit"):
        contrast(d, "LY", a[key], b[key])
    d["LY", "變" + f["lines"][moving - 1]["to_kin"]] = 1
    idx = {r["line"]: ZHI.index(r["stem_branch"][1]) for r in (a, b)}
    group = liuren.ELEMENT
    m = ZHI.index(month)
    d["LN", REL[(group[idx[b["line"]]] - group[idx[a["line"]]]) % 5]] = 1
    for r, sign in ((a, 1), (b, -1)):
        z = idx[r["line"]]
        mix = (group[z] - group[m]) % 5
        delta = (group[z] - group[ZHI.index(r["to"][1])]) % 5
        for k, test in (
            ("動", r["moving"]),
            ("月破", (z - m) % 12 == 6),
            ("日沖", (z - j) % 12 == 6),
            ("旬空", empty(j, z)),
            ("得令", mix == 0),
            ("月生", mix == 1),
            ("化回頭生", r["moving"] and delta == 1),
            ("化回頭克", r["moving"] and delta == 2),
        ):
            if test:
                d["LN", k] = d.get(("LN", k), 0) + sign
    return d


def facts(t, mode="standard"):
    if mode not in (
        "standard",
        "zhirun",
        "maoshan",
        "yin",
        "minute",
        "number",
        "jieqi",
        "zi",
    ):
        raise ValueError("動態判準設定未登記")
    method = mode if mode in ("zhirun", "maoshan", "yin", "minute") else "chaibu"
    j = t.day if mode == "zi" else t.index
    out = hour(*layout(t, method)).copy()
    out.update(day_rules(t.term < 12, t.day))
    out.update(liuren_facts(j, t.hour_zhi, general(t.term, mode == "jieqi")))
    if mode == "number":
        x = mh.numbers(
            t.local.month * 100 + t.local.day,
            t.local.hour * 60 + t.local.minute + 1,
            t.month,
        )
    else:
        x = mh.lunar_time(*t.lunar, t.hour_zhi, t.month)
    out.update(plum(x.main, x.moving, t.month))
    out.update(lines(x.main, x.moving, j, t.month))
    return out
