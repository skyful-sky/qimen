"""條件置換與同盤資料內上限。每次置換以原始列為單位，保持群組成員與樣本數。"""

from __future__ import annotations

from datetime import datetime, UTC, timedelta
from functools import lru_cache
import json

import numpy as np
import pandas as pd

from qimen_lab.calendar import pillars
from qimen_lab.ziwei import sanhe
from qimen_lab.data.splits import ROOT, RESTRICT, OPEN, load

DESIGN = json.loads((ROOT / "configs/negative_controls.json").read_bytes())


def codes(*columns):
    return pd.factorize(pd.MultiIndex.from_arrays(columns), sort=False)[0]


def strata(d, name):
    if name in ("wikidata", "cura", "east_asian", "annual", "occupation"):
        return codes(d.date // 10000, ((d.date // 100) % 100 - 1) // 3, d.sex, d.region)
    if name == "football":
        return codes(d.fold, d.league, d.season, (d.closing * 10).astype(int))
    if name == "market":
        return codes(d.fold, (d.quote * 10).astype(int), d.ts // (86400 * 90))
    if name == "fomc":
        return codes(d.fold, d.ts // (365 * 86400))
    if name == "quake":
        return codes(d.uid)
    raise ValueError("未知置換層")


def permutations(groups, n=1000, seed=1072026):
    """向量化 Fisher-Yates。每個長度相同的組在列方向獨立亂排。"""
    g = np.asarray(groups)
    order = np.argsort(g, kind="stable")
    counts = np.bincount(g)
    offsets = np.cumsum(counts) - counts
    blocks = []
    for size in np.unique(counts[counts > 1]):
        blocks.append(order[offsets[counts == size, None] + np.arange(size)])
    rng = np.random.default_rng(seed)
    for _ in range(n):
        result = np.arange(len(g))
        for b in blocks:
            result[b] = rng.permuted(b, axis=1)
        yield result


def _pair_counts(c, y):
    n = np.bincount(c).astype(np.int64)
    pos = np.bincount(c, weights=y).astype(np.int64)
    den = n * (n - 1) // 2
    equal = den - pos * (n - pos)
    return n, pos, den, equal


def _reference(key, season, y):
    """在每個年季中排除同盤對，等價於對其餘對均勻抽樣取期望。"""
    joint = codes(key, season)
    _, _, den0, eq0 = _pair_counts(season, y)
    _, _, den1, eq1 = _pair_counts(joint, y)
    # 聯合鍵到年季的映射，依原始列賦值，避免二次列舉所有人對。
    owner = np.empty(len(den1), dtype=int)
    owner[joint] = season
    twin = np.bincount(owner, weights=den1, minlength=len(den0))
    same = np.bincount(owner, weights=eq1, minlength=len(den0))
    eligible = (twin > 0) & (den0 > twin)
    if not np.any(eligible):
        return dict(matched_pairs=0, reference=None, observed=None, difference=None)
    total = twin[eligible].sum()
    ref = np.average(
        ((eq0 - same)[eligible] / (den0 - twin)[eligible]), weights=twin[eligible]
    )
    observed = same[eligible].sum() / total
    return dict(
        matched_pairs=int(total),
        reference=float(ref),
        observed=float(observed),
        difference=float(observed - ref),
    )


def collision(key, y, residual, season):
    n, pos, den, eq = _pair_counts(key, y)
    pairs = int(den.sum())
    tied = n >= 2
    people = int(n[tied].sum())
    rsum = np.dot(residual, residual)

    def stat(r):
        if not pairs:
            return None
        sums = np.bincount(key, weights=r, minlength=len(n))
        return float((sums.dot(sums) - rsum) / (2 * pairs))

    summary = dict(
        n=len(y),
        unique=len(n),
        repeated_groups=int(tied.sum()),
        mixed_groups=int(((pos > 0) & (pos < n)).sum()),
        pairs=pairs,
        people_in_twins=people,
        agreement=float(eq.sum() / pairs) if pairs else None,
        oracle_accuracy=float(np.maximum(pos, n - pos)[tied].sum() / people)
        if people
        else None,
        statistic=stat(residual),
        control=_reference(key, season, y),
    )
    return summary, stat


@lru_cache(maxsize=50000)
def _triplet(day):
    return pillars(datetime.strptime(str(day), "%Y%m%d").replace(hour=12))[:3]


@lru_cache(maxsize=20000)
def _clockkey(ts):
    return pillars(datetime.fromtimestamp(ts, UTC).replace(tzinfo=None))[2:]


def ziwei_key(t):
    # 不代填缺失性別。兩種生理性別排盤的有序配對須同時一致。
    pairs = []
    for sex in ("male", "female"):
        c = sanhe(t.date(), (t.hour + 1) // 2, sex)
        pal = tuple(
            (
                b,
                p["name"],
                p["stem"],
                tuple(sorted(p["stars"])),
                p["changsheng"],
                p["boshi"],
            )
            for b, p in sorted(c["palaces"].items())
        )
        pairs.append(
            (
                c["life"],
                c["body_palace"],
                c["class"],
                tuple(sorted(c["mutagens"].items())),
                pal,
            )
        )
    return tuple(pairs)


def signatures(d, name):
    if name == "wikidata":
        triplets = [_triplet(day) for day in d.date]
        return dict(ymd=codes(d.date), three=codes(*zip(*triplets)))
    if name == "cura":
        clocks = [
            datetime.fromtimestamp(t, UTC).replace(tzinfo=None) + timedelta(minutes=m)
            for t, m in zip(d.ts, d.offset)
        ]
        four = codes(*zip(*(pillars(t) for t in clocks)))
        by_signature = {}
        zw = np.array(
            [by_signature.setdefault(ziwei_key(t), len(by_signature)) for t in clocks]
        )
        return dict(four=four, ziwei=zw)
    if name == "football":
        # 聯賽標準時為 GMT。鍵含日柱及時支，英國夏令時不作二次修正。
        keys = [(a, b[1]) for a, b in (_clockkey(t) for t in d.ts)]
        return dict(kickoff=codes(*zip(*keys)))
    raise ValueError("未預登記此項比較")


def with_offsets(name):
    d = load(name)
    if name == "quake":
        from qimen_lab.data.dynamic import paired

        d = paired(d)
    off = pd.read_parquet(
        (RESTRICT if name == "cura" else OPEN) / "offsets" / f"{name}.parquet"
    )
    if (
        not off.uid.equals(d.uid)
        or not off.fold.equals(d.fold)
        or name == "quake"
        and not off.ts.equals(d.ts)
    ):
        raise ValueError("普通基準沒有精確對位")
    return d.assign(p0=off.p0)


def evaluate(name):
    d = with_offsets(name)
    d = d[d.fold >= 0].reset_index(drop=True)
    strata_id = strata(d, name)
    size = np.bincount(strata_id)
    season = codes(d.date // 10000, ((d.date // 100) % 100 - 1) // 3)
    residual = (d.y - d.p0).to_numpy()
    summaries, statistics = {}, {}
    for label, key in signatures(d, name).items():
        summaries[label], statistics[label] = collision(
            key, d.y.to_numpy(), residual, season
        )
    null = {k: [] for k in summaries}
    for index in permutations(strata_id, DESIGN["n"], DESIGN["seed"]):
        r = residual[index]
        for label, fn in statistics.items():
            if summaries[label]["pairs"]:
                null[label].append(fn(r))
    for label, values in null.items():
        row = summaries[label]
        row.update(
            strata=len(size),
            movable=int(size[size > 1].sum()),
            permutations=len(values),
        )
        if values:
            arr = np.array(values)
            row.update(
                raw_p=float(
                    (1 + (arr >= row["statistic"] - 1e-14).sum()) / (1 + len(arr))
                ),
                null_mean=float(arr.mean()),
                null_sd=float(arr.std(ddof=1)),
                null_95=np.quantile(arr, [0.025, 0.975]).tolist(),
            )
        else:
            row.update(raw_p=None, null_mean=None, null_sd=None, null_95=None)
    return summaries, null
