"""誤差矩陣、方向專一性與覆蓋曲線，全部按同來源、同一列比較。"""

import numpy as np
from scipy.stats import rankdata

from ..data.splits import NATAL, ROOT
from ..research.custody import read_json
from ..research.statistics import costs, prob
from .protocol import PLAN, book, families
from .stack import correctness


def association(p, y, base):
    residual = np.asarray(y)[:, None] - p

    def corr(a):
        z = a - np.mean(a, axis=0)
        cov = z.T @ z / (len(z) - 1)
        s = np.sqrt(cov.diagonal())
        active = s > 1e-11
        out = np.divide(
            cov, np.outer(s, s), out=np.zeros_like(cov), where=np.outer(active, active)
        )
        return cov, [
            [float(v) if active[i] and active[j] else None for j, v in enumerate(row)]
            for i, row in enumerate(out)
        ]

    cov, e = corr(residual)
    _, r = corr(p - np.asarray(base)[:, None])
    return dict(covariance=cov, errors=e, increments=r)


def correlations(name, d, pred):
    keys = [
        "T0",
        *["R1-" + v for v in families(name)],
        *["R2-" + v for v in families(name)],
        "R3-sky",
        "R4-Stack",
    ]
    return dict(
        names=keys,
        n=len(d),
        **association(np.column_stack([pred[k] for k in keys]), d.y, pred["T0"]),
    )


def support(x, sign, y):
    pos = np.any(x * sign > 1e-7, axis=1)
    neg = np.any(x * sign < -1e-7, axis=1)
    vote = (x * sign).sum(axis=1)
    fixed = abs(vote) > 1e-6
    fits = np.where(y == 1, pos, neg)
    return dict(
        n=len(y),
        any=float((pos | neg).mean()),
        yes=pos.mean(),
        no=neg.mean(),
        both=(pos & neg).mean(),
        unique=(pos ^ neg).mean(),
        posthoc=fits.mean(),
        reversed=np.where(y == 1, neg, pos).mean(),
        net_coverage=fixed.mean(),
        net_accuracy=((vote[fixed] > 0) == y[fixed]).mean() if fixed.any() else None,
    )


def specificity(name, d, x):
    natal = name in NATAL
    chart = book(natal)
    k = (
        (0 if name in ("annual", "wikidata") else 1)
        if natal
        else ["football", "market", "quake", "fomc"].index(name)
    )
    stage = "natal" if natal else "dynamic"
    plan = read_json(ROOT / f"configs/{stage}_trials.json")[name]
    signs = np.array([r.polarities[k] for r in chart.rules])
    out = {}
    for school, f in {**plan["fixed"], "All": plan["active"]}.items():
        use = chart.mask(*f) & (signs != 0)
        out[school] = support(x[:, use], signs[use], d.y.to_numpy())
    return out


def share(confidence, fold, target):
    """各折取固定比例，同分點均分邊界權重，完全不看結果。"""
    weights = np.empty(len(fold))
    for k in np.unique(fold):
        take = fold == k
        x = -confidence[take]
        lo = rankdata(x, method="min") - 1
        hi = rankdata(x, method="max")
        weights[take] = np.clip((take.sum() * target - lo) / (hi - lo), 0, 1)
    return weights


def curve(y, p, p0, attrs, fold):
    y = np.asarray(y)
    p, p0 = prob(p), prob(p0)
    loss, bs = costs(y, p)
    ordinary, bs0 = costs(y, p0)
    hit = correctness(p, y)
    c = attrs["confidence"]

    def row(w):
        if not w.sum():
            return dict(n=0, coverage=0)
        mean = lambda a: float(w @ a / w.sum())
        return dict(
            n=float(w.sum()),
            coverage=w.mean(),
            accuracy=mean(hit),
            baseline_accuracy=mean(correctness(p0, y)),
            logloss=mean(loss),
            baseline_ll=mean(ordinary),
            brier=mean(bs),
            baseline_brier=mean(bs0),
            bss=1 - mean(bs) / mean(bs0),
            agreement=mean(c),
            expected_hit=mean(attrs["reliability"]),
        )

    call = attrs["call"].astype(float)
    return dict(
        grid=[row(share(c, fold, target)) for target in PLAN["consensus"]["coverage"]],
        strong=row(call),
        abstain=row(1 - call),
    )


def direction(indicator, residual, period, min_rows):
    eras = []
    for label in np.unique(period):
        take = period == label
        if take.sum() >= min_rows:
            point = residual[take] @ indicator[take]
            eras.append(dict(start=int(label), n=int(take.sum()), scores=point))
    if not eras:
        return [], np.zeros(indicator.shape[1], int)
    return [dict(start=v["start"], n=v["n"]) for v in eras], np.sum(
        np.array([v["scores"] for v in eras]) > 1e-9, axis=0
    )
