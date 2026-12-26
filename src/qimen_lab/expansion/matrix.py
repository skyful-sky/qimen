"""從無人物日格取得盤面、純古法時辰平均與星曆。人口先驗在兩種盤面保持相同。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from functools import cache
from itertools import batched

import numpy as np
import zstandard as zstd
from scipy.special import expit

from ..data.common import ROOT
from ..natal.domain_clock import WIDTH, build, validate
from ..natal.domain_rules import SCHOOLS, book, domain, features
from ..research.astronomy import date_features
from ..research.sparse import Design
from ..vault import ensure, sha256
from .baseline import whitelist
from .fetch import YEARS, days
from .outcomes import rank

BANK = ROOT / "data/features/domains/clock.zst"
INFO = ROOT / "reports/expansion/domain_clock.json"


@cache
def dates():
    return tuple(int(t.strftime("%Y%m%d")) for y in YEARS for t in days(y))


@cache
def index():
    return {day: i for i, day in enumerate(dates())}


@cache
def clock():
    meta = json.loads(INFO.read_bytes())
    ensure(sha256(BANK) == meta["sha256"], "排盤表異動")
    raw = zstd.ZstdDecompressor().decompress(
        BANK.read_bytes(), max_output_size=27_000_000
    )
    ensure(hashlib.sha256(raw).hexdigest() == meta["table_sha256"], "日格內容異動")
    return validate(np.frombuffer(raw, np.int8).reshape(len(dates()), 2, 12, WIDTH))


@cache
def peers():
    out = {}
    for k in dates():
        out.setdefault((k // 10000, ((k // 100) % 100 - 1) // 3), []).append(k)
    return {v: tuple(k for k in a if k != v) for a in out.values() for v in a}


def shifted(d):
    v = whitelist(d)
    get = peers()
    v["date"] = [
        get[k][rank("day-control", uid) % len(get[k])]
        for k, uid in zip(v.date, d.uid, strict=True)
    ]
    ensure((v.date.to_numpy() != d.date.to_numpy()).all(), "替身日期未移動")
    return v


@cache
def annual_sky(year):
    # 預先固定的年級數值積分，不等同實際發生時刻。
    q = [date_features(year * 10000 + m * 100 + 15)[:-3] for m in (2, 5, 8, 11)]
    return np.r_[np.mean(q, axis=0), (year - 4) % 60]


@dataclass
class Inputs:
    design: Design
    classic: dict
    sky: np.ndarray


@cache
def polarity(task):
    c = book()
    j = c.domains.index(domain(task))
    return np.column_stack(
        [
            np.array([r.polarities[j] for r in c.rules]) * c.mask(*tags)
            for tags in SCHOOLS.values()
        ]
    ).astype(np.float32)


def take(task, frame, *, external=False):
    v = whitelist(frame)
    ensure(v.sex.isin([0, 1, 2]).all(), "未知性別編碼")
    timed = "event_year" in v
    times = v.event_year if timed else np.zeros(len(v), int)
    rows = list(zip(v.date, v.sex, times, strict=True))
    unique = list(dict.fromkeys(rows))
    seq = {k: j for j, k in enumerate(unique)}
    reverse = np.array([seq[k] for k in rows])
    catalog = book()
    acc = np.zeros((len(seq), len(catalog.rules)), np.float32)
    classic = np.zeros((len(seq), 3), np.float64)
    outside = sorted({day for day, _, _ in unique if day not in index()})
    ensure(not outside or external, "生日超出訓練日格")
    other = {}
    for chunk in batched(outside, 80):
        other.update(zip(chunk, build(chunk), strict=True))
    bases = clock()
    w = polarity(task)
    # 兩性分層僅供未知性別等權積分，同一列的時辰先求機率才平均。
    for sex in (1, 2):
        use = [i for i, (_, s, _) in enumerate(unique) if s in (0, sex)]
        for selected in batched(use, 384):
            ii = np.array(selected, int)
            ds, g, yr = np.asarray([unique[i] for i in ii]).T
            chart = np.stack(
                [
                    other[k][sex - 1] if k in other else bases[index()[k], sex - 1]
                    for k in ds
                ]
            )
            x = features(
                chart.reshape(-1, WIDTH), np.repeat(ds // 10000, 12), np.repeat(yr, 12)
            ).astype(np.float32)
            weight = np.where(g == 0, 0.5, 1.0)[:, None]
            acc[ii] += weight * x.reshape(len(ii), 12, -1).mean(axis=1)
            scores = expit(0.35 * (x @ w) / np.sqrt(np.maximum(abs(x) @ abs(w), 1)))
            classic[ii] += weight * scores.reshape(len(ii), 12, -1).mean(axis=1)
    raw = [date_features(day) for day, _, _ in unique]
    z = np.asarray(raw, dtype=np.float32)
    if timed:
        z = np.column_stack(
            [z, np.array([annual_sky(y) for _, _, y in unique], np.float32)]
        )
    ensure(np.isfinite(z).all(), "星曆不完整")
    return Inputs(
        Design(acc, reverse),
        {"R1-" + k: classic[reverse, i] for i, k in enumerate(SCHOOLS)},
        z[reverse],
    )
