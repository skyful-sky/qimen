"""大六壬。按《大六壬大全》九宗門及鎖定版 kinliuren 的取法排列。

使用整數位置獨立計算，子為 0。三傳優先序固定，涉害採孟仲季序。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from lunar_python import Solar

from qimen_lab.calendar import GAN, ZHI, ChartClock

ZHONG = "大寒 冬至 小雪 霜降 秋分 處暑 大暑 夏至 小滿 穀雨 春分 雨水".split()
JIE = "小寒 大雪 立冬 寒露 白露 立秋 小暑 芒種 立夏 清明 驚蟄 立春".split()
HOUSING = (2, 4, 5, 7, 5, 7, 8, 10, 11, 1)
# 木、火、土、金、水依相生序編為 0..4
ELEMENT = (4, 2, 0, 0, 2, 1, 1, 2, 3, 3, 2, 4)
GENERALS = "貴蛇雀合勾龍空虎常玄陰后"
NOBLE = (
    ("丑子亥亥丑子丑午巳巳", "未申酉酉未申未寅卯卯"),
    ("未申酉亥丑子丑寅卯巳", "丑子亥酉未申未午巳卯"),
)
PUNISH = (3, 10, 5, 0, 10, 8, 0, 1, 2, 3, 7, 5)
TRAD = str.maketrans("处满谷惊种蛰", "處滿穀驚種蟄")


@dataclass(frozen=True)
class Course:
    day: str
    hour: str
    general: str
    sky: str  # 依地盤子至亥排列
    lessons: tuple[str, ...]
    transmissions: str
    generals: str  # 依天盤子至亥排列
    kind: str
    group: str


def month_general(clock: ChartClock, method: str = "zhongqi") -> str:
    """使用 UTC+8 曆表的交節瞬間。中氣過宮或提早在前一節換將。"""
    lunar = Solar.fromYmdHms(*clock.almanac.timetuple()[:6]).getLunar()
    if method == "zhongqi":
        term, names = lunar.getPrevQi(), ZHONG
    elif method == "jieqi":
        term, names = lunar.getPrevJie(), JIE
    else:
        raise ValueError("未知換將法")
    return ZHI[names.index(term.getName().translate(TRAD))]


def _three(stem: int, branch: int, shift: int, bottom: tuple, top: tuple):
    yang = stem % 2 == 0
    de = stem // 2
    low = [de] + [ELEMENT[i] for i in bottom[1:]]
    high = [ELEMENT[i] for i in top]

    def select(indices):
        if len(indices) == 1:
            return indices[0], None
        like = [i for i in indices if top[i] % 2 == stem % 2]
        if len(like) == 1:
            return like[0], "比用"
        # 寅巳申亥為孟，子卯午酉為仲，丑辰未戌為季。同級取前課。
        return max(like or indices, key=lambda i: (1 - bottom[i]) % 3), "涉害"

    def follow(first):
        return tuple((first + j * shift) % 12 for j in range(3))

    theft = [i for i in range(4) if (high[i] - low[i]) % 5 == 2]
    direct = theft or [i for i in range(4) if (low[i] - high[i]) % 5 == 2]
    unique = [i for i in direct if not any(top[j] == top[i] and j < i for j in direct)]
    if unique:
        index, kind = select(unique)
        first = top[index]
        kind = kind or ("重審" if theft else "元首")
    if shift == 0:
        first = first if unique else (bottom[0] if yang else branch)
        middle = PUNISH[first]
        last = PUNISH[middle]
        if last == first and middle not in (4, 6, 9, 11):
            last = (middle + 6) % 12
        return "伏吟", (first, middle, last)
    if shift == 6:
        if unique:
            return "反吟", follow(first)
        if branch not in (1, 7):
            raise ValueError("反吟無克且無適用驛馬")
        return "反吟", (11 if branch == 1 else 5, top[2], top[0])
    if unique:
        return kind, follow(first)
    if bottom[0] == branch:
        first = (top[0] + 2 if yang else top[3] - 2) % 12
        return "八專", (first, top[0], top[0])
    remote = [i for i in range(1, 4) if (de - high[i]) % 5 == 2] or [
        i for i in range(1, 4) if (high[i] - de) % 5 == 2
    ]
    if remote:
        return "遙克", follow(top[select(remote)[0]])
    if len(set(bottom)) == 3:
        first = (HOUSING[(stem + 5) % 10] + shift if yang else branch + 4) % 12
        return "別責", (first, top[0], top[0])
    if len(set(bottom)) != 4:
        raise ValueError("四課不備")
    return "昴星", (((9 + shift) % 12, top[2], top[0]) if yang else ((9 - shift) % 12, top[0], top[2]))


@lru_cache(maxsize=17280)
def cast(day: str, hour: str, general: str, noble: int = 0) -> Course:
    if len(day) != 2 or len(hour) != 1 or len(general) != 1 or noble not in (0, 1):
        raise ValueError("六壬輸入不符")
    ds, db, hb, yj = GAN.index(day[0]), ZHI.index(day[1]), ZHI.index(hour), ZHI.index(general)
    if (ds - db) % 2:
        raise ValueError("日干支陰陽不合")
    delta = (yj - hb) % 12
    home = HOUSING[ds]
    base = (home, (home + delta) % 12, db, (db + delta) % 12)
    upper = tuple((i + delta) % 12 for i in base)
    kind, trans = _three(ds, db, delta, base, upper)
    lessons = tuple(
        ZHI[b] + (ZHI[a] if i else day[0]) for i, (a, b) in enumerate(zip(base, upper, strict=True))
    )
    principal = ZHI.index(NOBLE[noble][int(not 3 <= hb <= 8)][ds])
    direction = -1 if 5 <= (principal - delta) % 12 <= 10 else 1
    generals = "".join(GENERALS[(i - principal) * direction % 12] for i in range(12))
    return Course(
        day,
        hour,
        general,
        ZHI[delta:] + ZHI[:delta],
        lessons,
        "".join(ZHI[i] for i in trans),
        generals,
        kind,
        "賊克" if kind in {"元首", "重審"} else kind,
    )


def chart(clock: ChartClock, method="zhongqi", *, noble=0, rollover="midnight") -> Course:
    _, _, day, hour = clock.pillars(rollover)
    return cast(day, hour[1], month_general(clock, method), noble)
