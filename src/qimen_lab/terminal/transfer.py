"""跨資料推論。只讀明示生時及地點，姓名、答案、事件結果無輸入介面。"""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfoNotFoundError

import numpy as np
import pandas as pd
from scipy.special import logit

from ..calendar import chart_clock
from ..data.occupations import LABELS
from ..fusion.execution import forecast_fused
from ..natal.moments import daykey
from ..research.confirmation import forecast, model_of, occupation_transfer
from ..research.statistics import offset, prob
from ..vault import ensure
from . import PLAN

SHIFT = PLAN["shifts"]
M = len(PLAN["models"])
S = len(SHIFT)
EXACT = [k for k in PLAN["models"] if k.startswith("Exact-")]
DAILY = [k for k in PLAN["models"] if k.startswith("R")]


def move(t, delta):
    n = monthrange(t.year, t.month)[1]
    return t.replace(day=(t.day - 1 + delta) % n + 1)


def local_time(value):
    if not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Subject:
    day: datetime
    sex: int
    clocks: tuple[dict, ...]

    def age(self, year):
        return year - self.day.year - int((self.day.month, self.day.day) != (1, 1))


def accurate(c, clock):
    """先確認實際鐘面，再生成同月負控制。不存在或歧義的民用時不猜。"""
    if (
        clock is None
        or not c.get("zone")
        or any(c.get(k) for k in ("approximate", "day_varies", "hour_varies"))
    ):
        return ()
    try:
        lat, lon = float(c["latitude"]), float(c["longitude"])
        if not (-90 <= lat <= 90 and -180 <= lon <= 180 and (lat or lon)):
            return ()
        zone = c["zone"]
        batch = []
        for delta in SHIFT:
            t = chart_clock(move(clock.replace(tzinfo=None), delta), zone)
            if (
                not delta
                and clock.tzinfo is not None
                and clock.utcoffset() != t.civil.utcoffset()
            ):
                return ()
            offset = (t.local - t.utc.replace(tzinfo=None)).total_seconds()
            if offset % 60:
                return ()
            batch.append(
                dict(
                    ts=int(t.utc.timestamp()),
                    date=daykey(t.local),
                    offset=int(offset // 60),
                    lat=lat,
                    lon=lon,
                    sex=0,
                    age=0,
                    region=0,
                    block=t.local.year,
                    fold=5,
                )
            )
        return tuple(batch)
    except (KeyError, ValueError, TypeError, OverflowError, ZoneInfoNotFoundError):
        return ()


def subject(c):
    clock = c.get("source_clock")
    source = (
        local_time(clock)
        if isinstance(clock, str) and len(clock) > 10 and ":" in clock[10:]
        else None
    )
    day = source or local_time(c["datetime"])
    if day is None:
        return None
    gender = {"male": 1, "female": 2, "男": 1, "女": 2, "m": 1, "f": 2}.get(
        str(c["gender"]).lower(), 0
    )
    return Subject(day, gender, accurate(c, source))


def daily(c, year, age):
    for delta in SHIFT:
        t = move(c.day, delta)
        row = dict(
            date=daykey(t),
            sex=c.sex,
            age=age,
            region=0,
            multi=0,
            block=year or t.year,
            fold=5,
        )
        if year:
            row["event_year"] = year
        yield row


def predict(name, rows):
    d = pd.DataFrame(rows)
    model = model_of(name)
    task, p, _ = forecast(name, d, model, unit=False)
    more, _, _ = forecast_fused(task, p)
    p.update(more)
    return task, model, p


def translate(base, shifted_base, raw, classic):
    """保留同人的原始普通機率，位移只作用在盤或星曆。"""
    return (
        prob(raw)
        if classic
        else offset(base, logit(prob(raw)) - logit(prob(shifted_base)))
    )


def cube(p, clock=None):
    """輸出 [路線, 人, 真時刻或負控制]。無可用精確資料時以日級先驗填入。"""
    q = {k: prob(v).reshape(-1, S) for k, v in p.items()}
    base = q["T0"][:, :1]
    out = np.broadcast_to(base, (M, len(base), S)).copy()
    for k in DAILY:
        i = PLAN["models"].index(k)
        out[i] = translate(base, q["T0"], q[k], k.startswith("R1-"))
        out[i, :, 0] = q[k][:, 0]
    if clock is not None:
        take, raw = clock
        z = {k: prob(v).reshape(-1, S) for k, v in raw.items()}
        for k in EXACT:
            label = k.removeprefix("Exact-")
            out[PLAN["models"].index(k), take] = translate(
                base[take], z["T0"], z[label], label.startswith("R1-")
            )
    return out


def estimate(cases, requested):
    """每個人和事件只算一次。傳回同時包含整組事前負控制的機率張量。"""
    result = {}
    for name in ("occupation", "wikidata", "annual"):
        needed = sorted(
            {(sid, year) for sid, domain, year in requested if domain == name}
        )
        if not needed:
            continue
        rows = []
        for sid, year in needed:
            c = cases[sid]
            age = c.age(year) if year else (60 if name == "wikidata" else 0)
            rows.extend(daily(c, year, age))
        task, model, p = predict(name, rows)
        clock = None
        if name == "occupation":
            take = [i for i, (sid, _) in enumerate(needed) if cases[sid].clocks]
            if take:
                timed = [u for i in take for u in cases[needed[i][0]].clocks]
                clock = take, predict("cura", timed)[2]
        a = cube(p, clock)
        ensure(
            a.shape == (M, len(needed), S) and np.all((a > 0) & (a < 1)),
            "跨樣本形狀錯誤",
        )
        if name == "occupation":
            # 先分配創意對其餘，再維持原本九類的條件比例。
            pilot = occupation_transfer(task, model, {"T0": p["T0"]})["T0"][::S]
            prop = pilot[:, 1:] / pilot[:, 1:].sum(axis=1, keepdims=True)
            u = np.concatenate(
                [a[..., None], (1 - a[..., None]) * prop[None, :, None, :]], axis=-1
            )
            ensure(
                np.allclose(u.sum(axis=-1), 1.0) and np.allclose(u[0, :, 0, :], pilot),
                "職業投影失真",
            )
        else:
            u = a[..., None]
        for i, (sid, year) in enumerate(needed):
            result[sid, name, year] = u[:, i]
    from ..expansion.transfer import estimate_life

    result.update(estimate_life(cases, requested))
    ensure(set(requested) == set(result), "跨來源事件未完整對位")
    return result


def target(atom, person):
    """只接受具備匹配終點、年代定義及年齡風險集的事件。"""
    if person is None or atom.magnitude is not None:
        return None
    if atom.domain in LABELS and atom.year_window is None and atom.age_window is None:
        return "occupation", 0, LABELS.index(atom.domain)
    if (
        atom.domain == "death_u60"
        and atom.year_window is None
        and atom.age_window == (0, 59)
    ):
        return "wikidata", 0, 0
    if atom.domain == "death" and atom.year_window and atom.age_window is None:
        a, b = atom.year_window
        if a == b and 59 <= person.age(a) <= 61:
            return "annual", a, 0
    return None
