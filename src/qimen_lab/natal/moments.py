"""出生命盤的鐘時與積分點。不以結果推時。"""

from datetime import UTC, date, datetime, timedelta
from functools import lru_cache
from typing import NamedTuple

from lunar_python import Solar

from ..calendar import ChartClock, equation_minutes

BASE = "standard"
MODES = (BASE, "apparent", "zi", "boundary", "leap")


@lru_cache(maxsize=65000)
def asdate(day):
    return date(day // 10000, day // 100 % 100, day % 100)


def daykey(t):
    return t.year * 10000 + t.month * 100 + t.day


@lru_cache(maxsize=65000)
def is_leap(day):
    d = asdate(day)
    return Solar.fromYmd(d.year, d.month, d.day).getLunar().getMonth() < 0


class Birth(NamedTuple):
    day: int
    sex: int
    year: int = 0
    ts: int | None = None
    offset: int | None = None
    lon: float | None = None
    lat: float | None = None

    @property
    def genders(self):
        if self.sex not in (0, 1, 2):
            raise ValueError("性別編碼無效")
        return (1, 2) if self.sex == 0 else (self.sex,)

    def clock(self, mode=BASE, delta=0):
        if self.ts is None or self.offset is None:
            raise ValueError("日級樣本不能假造出生分鐘")
        utc = datetime.fromtimestamp(self.ts + delta * 60, UTC)
        wall = utc.replace(tzinfo=None) + timedelta(minutes=self.offset)
        local = wall
        if mode == "apparent":
            if self.lon is None or not -180 <= self.lon <= 180:
                raise ValueError("真太陽時缺少東經度")
            local = utc.replace(tzinfo=None) + timedelta(
                minutes=4 * self.lon + equation_minutes(utc)
            )
        return ChartClock(utc, local, wall, "apparent" if mode == "apparent" else BASE)

    def grid(self, mode=BASE):
        """分開回傳時間擾動、十二時辰與未知性別，供不同層次平均。"""
        if mode not in MODES:
            raise ValueError("未註冊時制")
        if self.ts is None:
            if mode not in (BASE, "leap"):
                raise ValueError("日級資料僅有閏月替代方案")
            return ((None, self.day, tuple(range(12)), 1.0),)
        points = (
            ((-15, 0.25), (0, 0.5), (15, 0.25)) if mode == "boundary" else ((0, 1.0),)
        )
        result = []
        for delta, weight in points:
            c = self.clock(mode, delta)
            t = c.local
            d = t.date() + timedelta(days=int(mode == "zi" and t.hour == 23))
            result.append((c, daykey(d), (((t.hour + 1) // 2) % 12,), weight))
        return result

    def tianji_keys(self, mode=BASE):
        for _, day, hours, _ in self.grid(mode):
            alt = mode == "leap" and is_leap(day)
            for hour in hours:
                for gender in self.genders:
                    yield (day, hour, gender, "origin-month" if alt else "split")


def births(frame):
    """只讀白名單。日級的分組鍵不含身分、死亡日期或職業。"""
    timed = "ts" in frame
    names = ["date", "sex"]
    if "event_year" in frame:
        names += ["event_year"]
    if timed:
        names += ["ts", "offset", "lon", "lat"]
    for r in frame[names].itertuples(index=False):
        yield Birth(
            int(r.date),
            int(r.sex),
            int(getattr(r, "event_year", 0)),
            int(r.ts) if timed else None,
            int(r.offset) if timed else None,
            float(r.lon) if timed else None,
            float(r.lat) if timed else None,
        )
