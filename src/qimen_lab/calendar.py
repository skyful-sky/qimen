"""以實際瞬間判斷節令，另以所選本地鐘點判定日、時。"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import math
from zoneinfo import ZoneInfo

import ephem
from lunar_python import Solar

GAN = "甲乙丙丁戊己庚辛壬癸"
ZHI = "子丑寅卯辰巳午未申酉戌亥"
Pillars = tuple[str, str, str, str]


def _eight(t: datetime, rollover: str):
    if t.tzinfo is not None or rollover not in {"midnight", "zi_start"}:
        raise ValueError("需指定無時區的排盤鐘點及有效換日法")
    e = Solar.fromYmdHms(*t.timetuple()[:6]).getLunar().getEightChar()
    e.setSect(1 if rollover == "zi_start" else 2)
    return e


def pillars(local: datetime, rollover: str = "midnight") -> Pillars:
    """原始曆表口徑，供東八區或重現來源已指定的時間。"""
    e = _eight(local, rollover)
    return e.getYear(), e.getMonth(), e.getDay(), e.getTime()


def luck_cycles(local: datetime, gender: str, rollover: str = "midnight") -> list[dict]:
    """重現上游本地曆表的大運，採三日折一年。"""
    if gender not in ("male", "female"):
        raise ValueError("大運方向需指定性別")
    yun = _eight(local, rollover).getYun(int(gender == "male"))
    return [{"pillar": d.getGanZhi(), "start": d.getStartYear(), "end": d.getEndYear(),
             "age": d.getStartAge()} for d in yun.getDaYun()[1:]]


def equation_minutes(utc: datetime) -> float:
    """格林威治視恆星時減太陽視赤經得到時角，扣除平太陽時。"""
    if utc.tzinfo is None:
        raise ValueError("均時差需有時區")
    instant = utc.astimezone(UTC).replace(tzinfo=None)
    obs = ephem.Observer()
    obs.date = ephem.Date(instant)
    sun = ephem.Sun(obs.date)
    apparent = 720 + (float(obs.sidereal_time()) - float(sun.ra)) * 720 / math.pi
    mean = (instant - instant.replace(hour=0, minute=0, second=0, microsecond=0)).total_seconds() / 60
    return (apparent - mean + 720) % 1440 - 720


@dataclass(frozen=True)
class ChartClock:
    utc: datetime
    local: datetime
    civil: datetime
    basis: str

    @property
    def almanac(self) -> datetime:
        return self.utc.replace(tzinfo=None) + timedelta(hours=8)

    def pillars(self, rollover: str = "midnight") -> Pillars:
        return pillars(self.almanac, rollover)[:2] + pillars(self.local, rollover)[2:]


def chart_clock(wall: datetime, zone: str, basis: str = "standard",
                longitude: float | None = None, *, fold: int | None = None) -> ChartClock:
    if wall.tzinfo is not None or fold not in (None, 0, 1):
        raise ValueError("傳入本地鐘點及有效的 fold")
    tz = ZoneInfo(zone)
    candidates = {}
    for index in (0, 1):
        t = wall.replace(tzinfo=tz, fold=index)
        if t.astimezone(UTC).astimezone(tz).replace(tzinfo=None) == wall:
            candidates[index] = t
    if not candidates:
        raise ValueError("此民用時間不存在")
    if len({v.utcoffset() for v in candidates.values()}) > 1 and fold is None:
        raise ValueError("此民用時間重複，請標記 fold")
    civil = candidates[fold or 0]
    utc = civil.astimezone(UTC)
    if basis == "standard":
        local = wall - (civil.dst() or timedelta())
    elif basis == "civil":
        local = wall
    elif basis == "apparent" and longitude is not None and -180 <= longitude <= 180:
        local = utc.replace(tzinfo=None) + timedelta(minutes=4 * longitude + equation_minutes(utc))
    else:
        raise ValueError("未知時制或真太陽時缺少有效東經度")
    return ChartClock(utc, local, civil, basis)
