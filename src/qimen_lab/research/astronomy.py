"""不含術數判準的物理對照。天體採當日分點地心座標，星曆輸入均為 UTC。"""

import math
from datetime import UTC, datetime, time, timedelta
from functools import lru_cache
from itertools import combinations

import ephem
import numpy as np

from ..natal.almanac import CYCLE, day_stem, month
from ..natal.moments import asdate, births, daykey

BODIES = (
    ephem.Sun,
    ephem.Moon,
    ephem.Mercury,
    ephem.Venus,
    ephem.Mars,
    ephem.Jupiter,
    ephem.Saturn,
)
PAIRS = tuple(combinations(range(7), 2))


def terms():
    names = [body.__name__ for body in BODIES]
    angles = names + ["phase"] + [f"sep_{names[i]}_{names[j]}" for i, j in PAIRS]
    return [
        f"{trig}{k}_{name}"
        for name in angles
        for k in (1, 2)
        for trig in ("sin", "cos")
    ]


def sky(t, lat=None, lon=None):
    if t.tzinfo is None or (lat is None) != (lon is None):
        raise ValueError("天文時間與座標缺漏")
    d = ephem.Date(t.astimezone(UTC).replace(tzinfo=None))
    objects = [body(d) for body in BODIES]
    longitude = [float(ephem.Ecliptic(b, epoch=d).lon) for b in objects]
    # 月相是有方向的黃經差，星間距是 0 到 π 的大圓角距。
    angles = [*longitude, longitude[1] - longitude[0]]
    angles.extend(float(ephem.separation(objects[i], objects[j])) for i, j in PAIRS)
    out = [
        v for a in angles for k in (1, 2) for v in (math.sin(k * a), math.cos(k * a))
    ]
    if lat is not None:
        if not -90 <= lat <= 90 or not -180 <= lon <= 180 or (lat, lon) == (0, 0):
            raise ValueError("星曆位置不合法")
        site = ephem.Observer()
        site.lat, site.lon = math.radians(lat), math.radians(lon)
        site.pressure = 0
        site.date = d
        out.append(float(ephem.Sun(site).alt))
    return out


def raw_indices(local, almanac, hour):
    y, m, _ = month(almanac)
    j = CYCLE.index(day_stem(daykey(local)))
    v = [CYCLE.index(y), CYCLE.index(m), j]
    if hour:
        v.append(((j + int(local.hour == 23)) * 12 + (local.hour + 1) // 2 % 12) % 60)
    return v


@lru_cache(maxsize=40000)
def date_features(day):
    midnight = datetime.combine(asdate(day), time())
    vectors = []
    for hour in range(1, 24, 2):
        t = midnight + timedelta(hours=hour)
        vectors.append(sky(t.replace(tzinfo=UTC)) + raw_indices(t, t, False))
    return np.mean(vectors, axis=0)


def birth_sky(seq):
    rows = []
    for b in seq:
        if b.ts is None:
            rows.append(date_features(b.day))
        else:
            clock = b.clock()
            rows.append(
                sky(clock.utc, b.lat, b.lon)
                + raw_indices(clock.local, clock.almanac, True)
            )
    return np.asarray(rows, dtype=np.float32)


def natal_data(d):
    keys = list(births(d))
    unique = list(dict.fromkeys(keys))
    lookup = {b: i for i, b in enumerate(unique)}
    first = np.array([lookup[b] for b in keys], dtype=np.int32)
    return birth_sky(unique), first
