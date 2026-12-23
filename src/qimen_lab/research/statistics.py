"""逐例嚴格適當評分、固定分箱校準及成對群集推斷。"""

from __future__ import annotations
import numpy as np
from scipy.special import expit, logit
from scipy.stats import t as student
from sklearn.metrics import roc_auc_score


def prob(p):
    p = np.asarray(p, dtype=np.float64)
    if not np.isfinite(p).all() or ((p < 0) | (p > 1)).any():
        raise ValueError("機率超界")
    return np.clip(p, 0.001, 0.999)


def costs(y, p):
    y = np.asarray(y)
    p = prob(p)
    if y.shape != p.shape or not np.isin(y, [0, 1]).all() or not len(p):
        raise ValueError("標籤或機率形狀無效")
    return -np.where(y == 1, np.log(p), np.log1p(-p)), np.square(y - p)


def reliability(y, p, k=10):
    p = prob(p)
    bins = np.minimum((p * k).astype(int), k - 1)
    n = np.bincount(bins, minlength=k)
    pred = np.bincount(bins, weights=p, minlength=k)
    obs = np.bincount(bins, weights=y, minlength=k)
    return [
        {
            "bin": i,
            "n": int(n[i]),
            "pred": float(pred[i] / n[i]),
            "obs": float(obs[i] / n[i]),
        }
        for i in np.flatnonzero(n).tolist()
    ]


def metrics(y, p, p0=None, *, calibration=False):
    y = np.asarray(y, dtype=float)
    ll, brier = costs(y, p)
    table = reliability(y, p)
    ece = sum(t["n"] * abs(t["pred"] - t["obs"]) for t in table) / len(y)
    auc = float(roc_auc_score(y, p)) if y.min() != y.max() else None
    out = dict(
        n=len(y),
        logloss=float(ll.mean()),
        brier=float(brier.mean()),
        auroc=auc,
        ece=ece,
        accuracy=float(
            np.mean(np.where(np.asarray(p) == 0.5, 0.5, (np.asarray(p) > 0.5) == y))
        ),
        rate=float(y.mean()),
        mean_p=float(prob(p).mean()),
    )
    if p0 is not None:
        l0, b0 = costs(y, p0)
        out.update(
            bss=float(1 - brier.mean() / b0.mean()), delta_ll=float((l0 - ll).mean())
        )
    if calibration:
        out["reliability"] = table
    return out


def adjust(ps, method="holm"):
    ps = np.asarray(ps, float)
    if not np.isfinite(ps).all() or ((ps < 0) | (ps > 1)).any():
        raise ValueError("機率無效")
    idx = np.argsort(ps, kind="stable")
    rank = np.arange(1, len(ps) + 1)
    if method == "holm":
        v = np.maximum.accumulate(ps[idx] * (len(ps) + 1 - rank))
    elif method == "bh":
        v = np.minimum.accumulate((ps[idx] * len(ps) / rank)[::-1])[::-1]
    else:
        raise ValueError("不支援的多重校正")
    out = np.ones_like(ps)
    out[idx] = np.minimum(v, 1)
    return out


def cluster_test(y, p, p0, groups, margin=0.002):
    """BSS 比率的群集影響函數。TOST 用 90% 區間，優勢用單尾。"""
    _, a = costs(y, p)
    _, b = costs(y, p0)
    value = (b - a).sum() / b.sum()
    _, g = np.unique(groups, return_inverse=True)
    parts = np.bincount(g, weights=(b - a) - value * b)
    n = len(parts)
    if n < 2:
        return dict(
            clusters=n, p=1.0, tost_p=1.0, equivalent=False, ci95=None, ci90=None
        )
    se = np.sqrt(n / (n - 1) * parts.dot(parts)) / b.sum()

    def upper(delta):
        if se < 1e-15:
            return float(delta <= 0)
        return float(student.sf(delta / se, n - 1))

    tost = max(upper(value + margin), upper(margin - value))

    def ci(q):
        h = student.ppf((1 + q) / 2, n - 1) * se
        return [float(value - h), float(value + h)]

    return dict(
        clusters=n,
        bss_se=float(se),
        p=upper(value),
        tost_p=tost,
        equivalent=tost < 0.05,
        ci95=ci(0.95),
        ci90=ci(0.90),
    )


def offset(p0, delta):
    return prob(expit(logit(prob(p0)) + np.asarray(delta)))
