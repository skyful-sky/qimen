"""出生盤逐點計算。對重複生日共用同一積分網格，不共用任何人的結果。"""

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from itertools import batched

import numpy as np

from ..data.common import ROOT, stable_bytes
from ..rules import locked_catalog
from . import bazi, qimen_features, ziwei_features
from .almanac import mingyu_keys
from .luck import luck_values
from .moments import BASE, births
from .native import CACHE, bridge, populate, values


@lru_cache
def table():
    return locked_catalog(ROOT / "configs/natal_rules.json")


@dataclass
class Grid:
    x: np.ndarray
    ptr: np.ndarray
    weight: np.ndarray
    rows: np.ndarray

    def reduce(self, a):
        if len(a) != len(self.x):
            raise ValueError("機率或特徵未對位")
        w = self.weight if a.ndim == 1 else self.weight[:, None]
        return np.add.reduceat(w * a, self.ptr[:-1], axis=0)

    def mean(self):
        return self.reduce(self.x)

    def validate(self, n):
        if (
            len(self.rows) != n
            or self.x.shape != (len(self.weight), len(table().rules))
            or self.ptr[0] != 0
            or self.ptr[-1] != len(self.x)
            or np.any(np.diff(self.ptr) <= 0)
            or self.rows.min() < 0
            or self.rows.max() >= len(self.ptr) - 1
            or self.x.dtype != np.int8
            or self.x.max() > 1
            or self.x.min() < -1
            or not np.allclose(self.reduce(np.ones(len(self.x))), 1)
        ):
            raise ValueError("命理矩陣或積分權重不合法")
        return self

    def score(self, domain, families):
        return self.reduce(table().classical(self.x, domain, families))[self.rows]


def _native(which, keys, save):
    if save:
        populate(which, keys)
        return values(which, keys)
    out = {}
    for batch in batched(sorted(keys), 3000):
        data = bridge(which, batch)
        out.update(zip(batch, data["data"] if which == "mingyu" else data, strict=True))
    return out


def generate(inputs, mode=BASE, *, save=False):
    rows = list(inputs)
    unique = list(dict.fromkeys(rows))
    index = {b: i for i, b in enumerate(unique)}
    pos = np.array([index[x] for x in rows], dtype=np.int32)
    del index
    c = table()
    luck = luck_values(unique, save=save)
    distinct_m = {k for b in unique for k in mingyu_keys(b, mode)}
    distinct_t = {k for b in unique for k in b.tianji_keys(mode)}
    m = _native("mingyu", distinct_m, save)
    t = _native("tianji", distinct_t, save)
    del distinct_t, distinct_m
    counts = [
        sum(len(h) * len(b.genders) for _, _, h, _ in b.grid(mode)) for b in unique
    ]
    ptr = np.cumsum([0, *counts], dtype=np.int32)
    x = np.zeros((ptr[-1], len(c.rules)), dtype=np.int8)
    weights = np.empty(ptr[-1], dtype=np.float32)
    j = 0
    for b in unique:
        mkeys = iter(mingyu_keys(b, mode))
        tkeys = iter(b.tianji_keys(mode))
        for clock, d, hours, p in b.grid(mode):
            qm = qimen_features.facts(clock)
            for h in hours:
                for gender in b.genders:
                    k, z = next(mkeys), next(tkeys)
                    dy = luck[(d, gender, b.year)][h] if b.year and b.ts is None else ""
                    f = bazi.facts(k, m[k], timed=clock is not None, luck=dy)
                    f.update(ziwei_features.tianji(t[z]))
                    f.update(ziwei_features.mainstream(z, b.year))
                    f.update(qm)
                    x[j] = c.vector(f)
                    weights[j] = p / (len(hours) * len(b.genders))
                    j += 1
        if next(mkeys, None) is not None or next(tkeys, None) is not None:
            raise ValueError("積分點遺漏")
    return Grid(x, ptr, weights, pos).validate(len(rows))


def fingerprint(inputs, mode):
    parts = [
        ROOT / "configs/natal_rules.json",
        ROOT / "configs/tianji_conditions.json",
        ROOT / "configs/natal_sources.lock.json",
        ROOT / "configs/sources.lock.json",
        ROOT / "package-lock.json",
        ROOT / "src/qimen_lab/rules.py",
        ROOT / "src/qimen_lab/calendar.py",
        ROOT / "src/qimen_lab/qimen.py",
        ROOT / "src/qimen_lab/ziwei.py",
    ]
    parts.extend(sorted((ROOT / "src/qimen_lab/natal").glob("*.py")))
    parts.extend(sorted((ROOT / "scripts").glob("natal_*.ts")))
    digest = hashlib.sha256(stable_bytes([mode, inputs]))
    for p in parts:
        digest.update(p.read_bytes())
    return digest.hexdigest()


def discovery_grid(name, d, mode=BASE, *, build=False):
    seq = list(births(d))
    file = CACHE / f"natal_{name}_{mode}.npz"
    key = fingerprint(seq, mode)
    if file.exists():
        with np.load(file, allow_pickle=False) as obj:
            if obj["key"].item() == key:
                return Grid(*(obj[k] for k in ("x", "ptr", "weight", "rows"))).validate(
                    len(seq)
                )
    if not build:
        raise ValueError("需先重建發現區特徵")
    g = generate(seq, mode, save=True)
    tmp = file.with_suffix(".tmp")
    with tmp.open("wb") as f:
        np.savez_compressed(f, key=key, x=g.x, ptr=g.ptr, weight=g.weight, rows=g.rows)
    tmp.replace(file)
    return g
