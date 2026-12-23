"""《梅花易數》卷一。初爻置最低位，陽 1、陰 0，外卦在高三位。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from lunar_python import Solar
from qimen_lab.calendar import ZHI

GUA = "乾兌離震巽坎艮坤"
BITS = (7, 3, 5, 1, 6, 2, 4, 0)
ELEMENTS = "木火土金水"
GUA_ELEMENT = dict(zip(GUA, "金金火木木水土土", strict=True))
DIRECTION = dict(zip(("西北", "西", "南", "東", "東南", "北", "東北", "西南"), GUA, strict=True))
BRANCH_ELEMENT = dict(zip(ZHI, "水土木木土火火土金金土水", strict=True))
NAMES = (
    "乾 履 同人 無妄 姤 訟 遯 否",
    "夬 兌 革 隨 大過 困 咸 萃",
    "大有 睽 離 噬嗑 鼎 未濟 旅 晉",
    "大壯 歸妹 豐 震 恆 解 小過 豫",
    "小畜 中孚 家人 益 巽 渙 漸 觀",
    "需 節 既濟 屯 井 坎 蹇 比",
    "大畜 損 賁 頤 蠱 蒙 艮 剝",
    "泰 臨 明夷 復 升 師 謙 坤",
)
HEX_NAMES = {a * 8 + b: NAMES[i].split()[j] for i, a in enumerate(BITS) for j, b in enumerate(BITS)}


def positive(n: int) -> int:
    if type(n) is not int or n <= 0:
        raise ValueError("起卦數須為正整數")
    return n


def trigram(n: int) -> str:
    return GUA[(positive(n) - 1) % 8]


def number(name: str) -> int:
    if name not in GUA_ELEMENT:
        raise ValueError("未知卦象")
    return GUA.index(name) + 1


def split(value: int) -> tuple[str, str]:
    if type(value) is not int or not 0 <= value < 64:
        raise ValueError("六爻須為 0 至 63 的位元表示")
    return GUA[BITS.index(value >> 3)], GUA[BITS.index(value & 7)]


def mutual(value: int) -> int:
    """三四五爻作上卦，二三四爻作下卦。乾坤亦用同一公式。"""
    split(value)
    return ((value >> 2) & 7) << 3 | ((value >> 1) & 7)


def reverse(value: int) -> int:
    split(value)
    return int(f"{value:06b}"[::-1], 2)


def relative(element: str, target: str) -> int:
    """依五行相生序，以第一參數為我。0 同，1 我生，2 我克，3 克我，4 生我。"""
    return (ELEMENTS.index(target) - ELEMENTS.index(element)) % 5


def strength(name: str, month_branch: str) -> str:
    if month_branch not in BRANCH_ELEMENT:
        raise ValueError("月令須為地支")
    return "旺相死囚休"[relative(BRANCH_ELEMENT[month_branch], GUA_ELEMENT[name])]


@dataclass(frozen=True)
class Plum:
    main: int
    moving: int
    inner: int
    changed: int
    opposite: int
    reversed: int
    body: str
    use: str
    relation: str
    body_season: str
    use_season: str

    @property
    def names(self) -> tuple[str, ...]:
        return tuple(
            HEX_NAMES[n] for n in (self.main, self.inner, self.changed, self.opposite, self.reversed)
        )


def cast(value: int, moving: int, month_branch: str) -> Plum:
    upper, lower = split(value)
    if positive(moving) > 6:
        raise ValueError("動爻上限六")
    body, use = (upper, lower) if moving <= 3 else (lower, upper)
    kind = ("比和", "體生用", "體克用", "用克體", "用生體")[
        relative(GUA_ELEMENT[body], GUA_ELEMENT[use])
    ]
    return Plum(
        value,
        moving,
        mutual(value),
        value ^ (1 << (moving - 1)),
        value ^ 63,
        reverse(value),
        body,
        use,
        kind,
        strength(body, month_branch),
        strength(use, month_branch),
    )


def numbers(upper: int, lower: int, month_branch: str, *, motion: int | None = None) -> Plum:
    """兩數相加取動爻。另報第三數時直接以第三數取爻。"""
    value = BITS[(positive(upper) - 1) % 8] * 8 + BITS[(positive(lower) - 1) % 8]
    n = upper + lower if motion is None else positive(motion)
    return cast(value, (n - 1) % 6 + 1, month_branch)


def direction(object_gua: str, bearing: str, hour: str, month_branch: str) -> Plum:
    """物象為上，後天方位為下。動爻加時支數，外應不從傳記推定。"""
    if bearing not in DIRECTION or hour not in BRANCH_ELEMENT:
        raise ValueError("須給定八方之一及時支")
    a, b = number(object_gua), number(DIRECTION[bearing])
    return numbers(a, b, month_branch, motion=a + b + ZHI.index(hour) + 1)


def lunar_time(year_zhi: str, month: int, day: int, hour_zhi: str, season: str) -> Plum:
    if (
        year_zhi not in BRANCH_ELEMENT
        or hour_zhi not in BRANCH_ELEMENT
        or positive(month) > 12
        or positive(day) > 30
    ):
        raise ValueError("農曆年月日時超界")
    a = ZHI.index(year_zhi) + 1 + month + day
    b = a + ZHI.index(hour_zhi) + 1
    return numbers(a, b, season, motion=b)


def from_time(local: datetime, *, season: str | None = None) -> Plum:
    """農曆年支、月、日、時支。閏月從本月。跨時區可另傳依瞬間取的月令。"""
    if local.tzinfo is not None:
        raise ValueError("須先換算為所選排盤鐘點")
    lunar = Solar.fromYmdHms(*local.timetuple()[:6]).getLunar()
    return lunar_time(
        lunar.getYearZhi(),
        abs(lunar.getMonth()),
        lunar.getDay(),
        lunar.getTimeZhi(),
        lunar.getMonthZhiExact() if season is None else season,
    )
