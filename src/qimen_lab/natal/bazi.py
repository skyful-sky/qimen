"""八字的可審計條件。未知時刻的十神與賓主只讀三柱。"""

from functools import lru_cache

from lunar_python.util import LunarUtil

from ..calendar import GAN, ZHI
from .catalog import REL, climate

HIDDEN = LunarUtil.ZHI_HIDE_GAN
TEN = LunarUtil.SHI_SHEN
# 地支相刑用有向次序之任一方向。自刑須兩柱並見。墓支按五行火土同墓。
PUNISH = {
    "子卯",
    "寅巳",
    "巳申",
    "申寅",
    "丑戌",
    "戌未",
    "未丑",
    "辰辰",
    "午午",
    "酉酉",
    "亥亥",
}
SUPPORT = {"正印", "偏印", "比肩", "劫财"}


def relations(guest, host):
    a, b = GAN.index(guest[0]), GAN.index(host[0])
    j, k = ZHI.index(guest[1]), ZHI.index(host[1])
    x, y = guest[1], host[1]
    flags = (
        abs(a - b) == 5,
        (j + k) % 12 == 1,
        abs(j - k) == 6,
        (j + k) % 12 == 7,
        x + y in PUNISH or y + x in PUNISH,
        y == "未戌戌丑辰"[a // 2],
        (a // 2 - b // 2) % 5 == 2,
    )
    return tuple(r for r, ok in zip(REL, flags, strict=True) if ok)


@lru_cache(maxsize=100000)
def natal_facts(gzs):
    if len(gzs) not in (3, 4):
        raise ValueError("必須三柱或四柱")
    master = gzs[2][0]
    surface = [TEN[master + p[0]] for i, p in enumerate(gzs) if i != 2]
    hidden = [TEN[master + s] for p in gzs for s in HIDDEN[p[1]]]
    principals = [TEN[master + HIDDEN[p[1]][0]] for p in gzs]
    out = {("ZP", "透干" + g) for g in surface}
    out.update(("ZP", "藏干" + g) for g in hidden)
    out.add(("ZP", "月令" + principals[1]))
    if principals[1] in SUPPORT:
        out.add(("ZP", "月令生扶"))
    if {"比肩", "劫财"}.intersection(hidden):
        out.add(("ZP", "日主通根"))
    if sum(g in SUPPORT for g in surface + principals) > len(surface + principals) / 2:
        out.add(("ZP", "比印過半"))
        if {"食神", "伤官"}.intersection(surface):
            out.add(("ZP", "食傷洩秀"))
    for i in (0, 1):
        for j in range(2, len(gzs)):
            out.update(
                ("MP", "年月日時"[i] + "年月日時"[j] + r)
                for r in relations(gzs[i], gzs[j])
            )
    return tuple(sorted(out))


def climate_rule(gzs, matches):
    quick, full = climate()
    day, month = gzs[2][0], gzs[1][1]
    # 同優先級採詞表的固定次序。無細則時回到日干月支速查首用。
    useful = quick[day][month][0][0]
    if matches:
        row = full[max(matches, key=lambda j: (full[j]["priority"], -j))]
        stems = row.get("recommendationStems")
        if stems:
            useful = stems[0]
        else:
            elem = row["usefulWuxing"]
            useful = "".join(s for s in GAN if "木火土金水"[GAN.index(s) // 2] == elem)
    present = any(gzs[i][0] in useful for i in (0, 1, 3))
    return ("QT", day + month), 1 if present else -1


def facts(key, raw, *, timed, luck=""):
    gzs, _, _, flow = key
    stars, annual, matches = raw
    out = dict.fromkeys(natal_facts(gzs if timed else gzs[:3]), 1)
    out.update({("SS", n): 1 for n in stars})
    code, sign = climate_rule(gzs, matches)
    out[code] = sign
    if flow:
        out.update({("YS", n): 1 for n in annual})
        for prefix, guest in (("歲日", flow), ("運日", luck)):
            if guest:
                out.update({("DY", prefix + r): 1 for r in relations(guest, gzs[2])})
    elif annual or luck:
        raise ValueError("沒有觀察年的資料不得引入歲運")
    return out
