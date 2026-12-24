"""從 lunar-python 逐年取交節秒與月柱，按日取日柱，重用於同日不同時辰。"""

from bisect import bisect_right
from datetime import datetime, time
from functools import lru_cache

from lunar_python import Solar
from lunar_python.util import LunarUtil

from ..calendar import GAN, ZHI
from .moments import BASE, asdate, daykey

CYCLE = tuple(LunarUtil.JIA_ZI)


def solar(dt):
    return Solar.fromYmdHms(*dt.timetuple()[:6])


@lru_cache(maxsize=400)
def terms(year):
    days = Solar.fromYmd(year, 6, 1).getLunar().getJieQiTable()
    times, info = [], []
    for idx, (_, s) in enumerate(days.items()):
        if idx >= 26:
            break
        t = datetime.strptime(s.toYmdHms(), "%Y-%m-%d %H:%M:%S")
        lunar = s.getLunar()
        e = lunar.getEightChar()
        times.append(t)
        info.append((e.getYear(), e.getMonth(), lunar.getPrevJieQi().getName()))
    if times != sorted(times) or not (times[0].year < year and times[-1].year == year):
        raise ValueError("節氣資料次序有誤")
    return times, info


def month(t):
    times, info = terms(t.year)
    return info[bisect_right(times, t) - 1]


@lru_cache(maxsize=65000)
def day_stem(day):
    d = asdate(day)
    return Solar.fromYmd(d.year, d.month, d.day).getLunar().getDayInGanZhi()


def lunar_key(c, day, hour, sex, year):
    """年、月看節令瞬間，日看本地換日版本，晚子時干依 lunar-python 的下一日。"""
    if c is None:
        local = almanac = datetime.combine(asdate(day), time(hour * 2))
    else:
        local, almanac = c.local, c.almanac
    y, m, term = month(almanac)
    d = day_stem(day)
    stem = GAN.index(d[0]) + int(local.hour == 23 and day == daykey(local))
    h = GAN[(stem * 2 + hour) % 10] + ZHI[hour]
    return ((y, m, d, h), term, sex, CYCLE[(year - 4) % 60] if year else "")


def mingyu_keys(birth, mode=BASE):
    for c, d, hours, _ in birth.grid(mode):
        for h in hours:
            for gender in birth.genders:
                yield lunar_key(c, d, h, gender, birth.year)


@lru_cache(maxsize=150000)
def luck_pillar(day, hour, sex, year):
    """僅有觀察年與日級出生日期時，對每個時辰分別由上游取十年運柱。"""
    if not year or sex not in (1, 2):
        raise ValueError("未定義的歲運")
    t = datetime.combine(asdate(day), time(hour * 2))
    e = solar(t).getLunar().getEightChar()
    yun = e.getYun(int(sex == 1))
    k = (year - yun.getStartSolar().getYear()) // 10 + 1
    if not 1 <= k <= 12:
        return ""
    return CYCLE[(CYCLE.index(e.getMonth()) + (k if yun.isForward() else -k)) % 60]
