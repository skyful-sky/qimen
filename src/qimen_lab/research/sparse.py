"""固定對數勝算的群組稀疏邏輯模型。只在傳入的訓練位置估計縮放及係數。"""

import json
from dataclasses import dataclass

import numpy as np
from scipy.special import expit, logit

from ..data.common import ROOT
from .controls import permutations
from .statistics import offset, prob

PLAN = json.loads((ROOT / "configs/learning_plan.json").read_bytes())
PARAM = PLAN["r2"]
KO = PLAN["knockoff"]


@dataclass
class Design:
    """重複盤只存一次。積分點可另用於預測的機率邊際化。"""

    x: np.ndarray
    rows: np.ndarray
    points: object = None

    @classmethod
    def plain(cls, x):
        return cls(np.ascontiguousarray(x, dtype=np.float32), np.arange(len(x)))

    def __post_init__(self):
        if (
            self.x.ndim != 2
            or not np.isfinite(self.x).all()
            or np.max(abs(self.x), initial=0) > 1.00001
            or self.rows.min() < 0
            or self.rows.max() >= len(self.x)
        ):
            raise ValueError("判準向量越界或缺漏")

    def predict(self, model, index, p0):
        coef = np.asarray(model["coef"])
        if coef.shape != (self.x.shape[1],):
            raise ValueError("模型欄數有誤")
        if not np.any(coef):
            return prob(p0)
        if self.points is None:
            return offset(p0, (self.x @ coef)[self.rows[index]] + model["bias"])
        g = self.points
        keys = self.rows[index]
        lengths = np.diff(g.ptr)[keys]
        take = (
            np.repeat(g.ptr[keys], lengths)
            + np.arange(lengths.sum())
            - np.repeat(np.cumsum(lengths) - lengths, lengths)
        )
        delta = (g.x @ coef)[take] + model["bias"]
        p = offset(np.repeat(p0, lengths), delta)
        return prob(np.add.reduceat(p * g.weight[take], np.cumsum(lengths) - lengths))


def knockoff_q(w):
    """Knockoff+ 尾數比。正差越大的條件可用不高於它的任一正閾值。"""
    w = np.asarray(w, float)
    q = np.ones(len(w))
    for threshold in np.unique(w[w > 0]):
        take = w >= threshold
        q[take] = np.minimum(q[take], (1 + np.sum(w <= -threshold)) / take.sum())
    return q


def _normalize(design, train, mask):
    rows = design.rows[train]
    u, inv, n = np.unique(rows, return_inverse=True, return_counts=True)
    select = np.flatnonzero(mask)
    x = design.x[np.ix_(u, select)].astype(np.float64)
    if len(x) == 0 or len(select) == 0:
        return None
    keep = np.ptp(x, axis=0) > 1e-7
    if not keep.any():
        return None
    x = x[:, keep]
    center = np.average(x, axis=0, weights=n)
    x -= center
    scale = np.maximum(np.sqrt(np.average(x * x, axis=0, weights=n)), PARAM["floor_sd"])
    return np.ascontiguousarray(x / scale), inv, center, scale, select[keep]


def _solve(x, idx, y, p0, groups, pi=None):
    """以相同盤面彙總梯度，保留每人的不同普通機率。"""
    n = len(y)
    eta = logit(prob(p0))
    ridge = PARAM["ridge"]
    rate = np.sqrt(PARAM["reference_n"] / n)
    l1 = rate * PARAM["lasso"]
    lgroup = rate * PARAM["group"]
    k = x.shape[1]
    block = [np.flatnonzero(groups == key) for key in np.unique(groups)]
    if pi is not None:
        idx2 = idx[pi]
        block += [a + k for a in block]
    size = k * (1 + (pi is not None))
    penalties = [(lgroup * np.sqrt(len(a)), a) for a in block]

    def mul(b):
        d = (x @ b[:k])[idx]
        if pi is not None:
            d += (x @ b[k:])[idx2]
        return d

    def back(r):
        a = x.T @ np.bincount(idx, weights=r, minlength=len(x))
        if pi is None:
            return a
        return np.r_[a, x.T @ np.bincount(idx2, weights=r, minlength=len(x))]

    def value(z, b):
        return (np.logaddexp(0.0, z).sum() - y.dot(z)) / n + ridge * 0.5 * b.dot(b)

    def prox(v, step):
        u = np.sign(v) * np.maximum(abs(v) - step * l1, 0.0)
        for pen, a in penalties:
            norm = np.linalg.norm(u[a])
            if norm:
                u[a] *= max(0, 1 - step * pen / norm)
        return u

    current = z = np.zeros(size)
    scale = 1.0
    step = 1.0
    gap = None
    for iteration in range(PARAM["iterations"]):
        linear = eta + mul(z)
        grad = back(expit(linear) - y) / n + ridge * z
        before = value(linear, z)
        step = min(step * 1.08, 2.0)
        while True:
            nxt = prox(z - step * grad, step)
            diff = nxt - z
            v = value(eta + mul(nxt), nxt)
            if v <= before + grad.dot(diff) + diff.dot(diff) / step / 2 + 1e-13:
                break
            step *= 0.5
            if step < 1e-10:
                raise ArithmeticError("群組模型步長失效")
        gap = float(np.max(abs(diff)) / step)
        if gap < PARAM["tol"]:
            current = nxt
            break
        new_scale = (1 + np.sqrt(1 + 4 * scale * scale)) / 2
        if np.dot(z - nxt, nxt - current) > 0:
            # 梯度重啟不查看外窗。
            z = nxt
            new_scale = 1.0
        else:
            z = nxt + (scale - 1) / new_scale * (nxt - current)
        scale = new_scale
        current = nxt
    return current, dict(
        iterations=iteration + 1,
        gap=gap,
        objective=float(
            v
            + l1 * abs(current).sum()
            + sum(p * np.linalg.norm(current[a]) for p, a in penalties)
        ),
    )


def fit(design, train, y, p0, groups, mask, *, strata=None):
    """輸入 y 與 p0 必須已限於 train，避免函數見到驗證標籤。"""
    y = np.asarray(y, float)
    p0 = prob(p0)
    if not (len(train) == len(y) == len(p0)) or not np.isin(y, [0, 1]).all():
        raise ValueError("訓練目標未對位")
    if strata is not None and len(strata) != len(train):
        raise ValueError("同層替身未對位")
    z = _normalize(design, train, mask)
    total = design.x.shape[1]
    weights = np.zeros(total)
    w = np.zeros(total)
    if z is None:
        return {"coef": weights, "bias": 0.0, "w": w, "iterations": 0, "gap": 0.0}
    x, idx, center, scale, keep = z
    pi = None if strata is None else next(permutations(strata, 1, PLAN["seed"]))
    b, meta = _solve(x, idx, y, p0, np.asarray(groups)[keep], pi)
    if pi is not None:
        w[keep] = abs(b[: len(keep)]) - abs(b[len(keep) :])
    weights[keep] = b[: len(keep)] / scale
    return dict(coef=weights, bias=float(-center @ weights[keep]), w=w, **meta)


def single_terms(design, train, y, p0, blocks=None):
    """每欄對固定偏移，單獨取一次 Newton 步。自助時以時間塊重抽。"""
    keys = design.rows[train]
    x = design.x
    residual = np.asarray(y, dtype=float) - p0
    var = p0 * (1 - p0)
    m = np.bincount(keys, minlength=len(x))
    center = (m @ x) / m.sum()

    def aggregate(r):
        return np.bincount(keys, weights=r, minlength=len(x))

    def ratio(numer, denom):
        return np.clip(
            numer / (denom + KO["ranking_ridge"]),
            -KO["coefficient_cap"],
            KO["coefficient_cap"],
        )

    centered = x - center
    coef = ratio(aggregate(residual) @ centered, aggregate(var) @ (centered**2))
    if blocks is None:
        return center, coef
    _, inv = np.unique(blocks, return_inverse=True)
    nblocks = inv.max() + 1
    from scipy.sparse import csr_matrix

    def by_block(v):
        return csr_matrix((v, (inv, keys)), shape=(nblocks, len(x)))

    a = by_block(residual) @ centered
    b = by_block(var) @ (centered**2)
    rng = np.random.default_rng(PLAN["seed"])
    counts = rng.multinomial(
        nblocks, np.full(nblocks, 1.0 / nblocks), size=KO["bootstrap"]
    )
    bounds = np.quantile(ratio(counts @ a, counts @ b), [0.05, 0.95], axis=0)
    return center, coef, bounds


def screened(design, train, y, p0, groups, mask, strata, blocks):
    augmented = fit(design, train, y, p0, groups, mask, strata=strata)
    q = knockoff_q(augmented["w"])
    _, _, interval = single_terms(design, train, y, p0, blocks)
    dead = np.max(abs(interval), axis=0) <= KO["equivalence_logodds"]
    selected = mask & (q <= KO["q"]) & ~dead
    model = fit(design, train, y, p0, groups, selected)
    audit = {
        "q": q,
        "w": augmented["w"],
        "equivalent": dead,
        "selected": selected,
        "interval": interval,
        "iterations": augmented["iterations"],
        "gap": augmented["gap"],
    }
    return model, audit
