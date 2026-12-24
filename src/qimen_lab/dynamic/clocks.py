"""只由 UTC、地理座標及已登記的時制決定排盤時刻。"""

from bisect import bisect_right
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from math import isfinite
from typing import NamedTuple

from lunar_python import Solar

from ..calendar import ZHI, equation_minutes
from ..liuren import JIE, TRAD, ZHONG
from ..natal.almanac import CYCLE, terms

# 冬至起，陽遁十二節氣，夏至起陰遁十二節氣。
TERMS = "冬至 小寒 大寒 立春 雨水 驚蟄 春分 清明 穀雨 立夏 小滿 芒種 夏至 小暑 大暑 立秋 處暑 白露 秋分 寒露 霜降 立冬 小雪 大雪".split()


def term_at(almanac):
    dates, info = terms(almanac.year)
    i = bisect_right(dates, almanac) - 1
    if i < 1:
        raise ValueError("節氣表缺前一節")
    name = info[i][2].translate(TRAD)
    return dates[i], TERMS.index(name), info[i][1][1]


def general(which, jie=False):
    # 引用前一個已過的中氣或節，不找最近節令。
    idx = which - (which - int(jie)) % 2
    name = TERMS[idx % 24]
    return ZHI[(JIE if jie else ZHONG).index(name)]


@lru_cache(maxsize=60000)
def civil_day(day):
    lunar = Solar.fromYmd(day.year, day.month, day.day).getLunar()
    return (
        CYCLE.index(lunar.getDayInGanZhi()),
        lunar.getYearZhi(),
        abs(lunar.getMonth()),
        lunar.getDay(),
    )


class Moment(NamedTuple):
    local: datetime
    reference: datetime
    term: int
    elapsed: float
    month: str
    index: int
    hour: int
    lunar: tuple

    @property
    def day(self):
        return (self.index + int(self.local.hour == 23)) % 60

    @property
    def hour_zhi(self):
        return ZHI[self.hour % 12]

    @property
    def minute(self):
        # kinqimen.jieqi.gangzhi 採原日零時子干，五馬遁從午支起，每十分一刻。
        zero = (self.index * 12) % 60
        start = (6, 18, 30, 42, 54)[zero % 5]
        return (start + 6 * self.local.hour + self.local.minute // 10) % 60


@lru_cache(maxsize=120000)
def moment(instant, shift):
    if instant.tzinfo != UTC or not isfinite(shift) or abs(shift) > 14 * 60:
        raise ValueError("排盤鐘時錯誤")
    raw = instant.replace(tzinfo=None)
    local = raw + timedelta(minutes=shift)
    almanac = raw + timedelta(hours=8)
    solar, term, month = term_at(almanac)
    day, *lunar = civil_day(local.date())
    h = ((day + int(local.hour == 23)) * 12 + (local.hour + 1) // 2 % 12) % 60
    return Moment(
        local,
        almanac,
        term,
        (almanac - solar).total_seconds(),
        month,
        day,
        h,
        tuple(lunar),
    )


def clock(name, ts, lon, ms=0, *, apparent=False, delta=0):
    if name not in ("football", "fomc", "market", "quake") or not 0 <= ms < 1000:
        raise ValueError("未定義任務或毫秒")
    t = datetime.fromtimestamp(int(ts) + delta, UTC) + timedelta(milliseconds=int(ms))
    valid = lon is not None and isfinite(lon) and -180 <= lon <= 180
    if name == "quake" and not valid:
        raise ValueError("缺地震經度")
    if apparent and valid:
        off = 4 * float(lon) + equation_minutes(t)
    elif name == "quake":
        off = 4 * float(lon)
    else:
        off = -300 if name == "fomc" else 0
    return moment(t, off)
