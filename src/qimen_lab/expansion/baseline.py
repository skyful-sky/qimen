"""人口、年齡、曆期基準。未知類別為零貢獻，結點固定，不從測試資料估尺度。"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
from scipy.interpolate import BSpline
from scipy.sparse import csr_matrix, hstack
from scipy.special import expit
from sklearn.linear_model import LogisticRegression

from ..research.statistics import prob
from ..vault import ensure
from .outcomes import TIMED
from .protocol import PLAN

T0 = PLAN["t0"]
BASE = ["date", "sex", "region", "multi", "age"]


def whitelist(d):
    cols = BASE + (["event_year"] if "event_year" in d else [])
    v = d[cols].copy().reset_index(drop=True)
    if "event_year" in v:
        ensure(
            np.array_equal(v.event_year - v.date // 10000 - 1, v.age),
            "事件年與足歲不一致",
        )
    else:
        ensure((v.age == 0).all(), "靜態目標不能設虛構年齡")
    return v


def basis(a, low, high):
    grid = np.arange(low, high + 1, T0["spacing"], dtype=float)
    knots = np.r_[[low] * 3, grid, [high] * 3]
    return BSpline.design_matrix(np.clip(a, low, high), knots, 3).toarray()[:, :-1]


@dataclass
class Controls:
    numeric: np.ndarray
    region: np.ndarray

    @property
    def ordinary(self):
        return np.column_stack([self.numeric, self.region])

    def train(self, tr, y):
        ensure(len(tr) == len(y), "偏移未對齊")
        if len(tr) < T0["minimum"] or len(np.unique(y)) < 2:
            return {"kind": "prior", "p": (np.sum(y) + 0.5) / (len(y) + 1.0)}
        r, idx = np.unique(self.region[tr], return_inverse=True)
        dummy = csr_matrix(
            (np.ones(len(tr)), (np.arange(len(tr)), idx)), shape=(len(tr), len(r))
        )
        x = hstack([csr_matrix(self.numeric[tr]), dummy], format="csr")
        model = LogisticRegression(alpha=T0["ridge"], tol=1e-8, max_iter=750).fit(x, y)
        width = self.numeric.shape[1]
        ensure(max(model.n_iter_) < 750, "普通模型尚未收斂")
        state = dict(
            kind="spline",
            coef=model.coef_[0, :width],
            bias=model.intercept_[0],
            region={str(v): w for v, w in zip(r, model.coef_[0, width:], strict=True)},
        )
        ensure(
            np.allclose(
                self.predict(tr, state),
                prob(model.predict_proba(x)[:, 1]),
                atol=1e-10,
                rtol=0,
            ),
            "一般先驗重建有誤",
        )
        return state

    def predict(self, idx, model):
        if model["kind"] == "prior":
            return np.full(len(idx), float(prob(model["p"])))
        r = np.array([model["region"].get(str(k), 0.0) for k in self.region[idx]])
        return prob(
            expit(self.numeric[idx] @ np.asarray(model["coef"]) + model["bias"] + r)
        )


def controls(d):
    v = whitelist(d)
    date = pd.to_datetime(v.date.astype(str), format="%Y%m%d")
    y = date.dt.year.to_numpy(float)
    phase = 2 * np.pi * (date.dt.day_of_year.to_numpy(float) - 1) / 365.25
    cols = [
        (y - 1960) / 20,
        basis(y, 1920, 2000),
        np.sin(phase),
        np.cos(phase),
        np.sin(2 * phase),
        np.cos(2 * phase),
        v.multi.to_numpy(float),
        (v.sex == 1).to_numpy(float),
        (v.sex == 2).to_numpy(float),
    ]
    if "event_year" in v:
        t = v.event_year.to_numpy(float)
        age = v.age.to_numpy(float)
        cols += [
            (age - 45) / 15,
            basis(age, 10, 100),
            (t - 1990) / 20,
            basis(t, 1950, 2030),
            np.eye(5)[(t % 5).astype(int)],
        ]
    num = np.column_stack(cols)
    ensure(np.isfinite(num).all(), "一般基準有缺欄")
    return Controls(num, v.region.to_numpy(int))


def prior(name):
    return (
        0.2
        if name.startswith("when_")
        else 1 / len(TIMED)
        if name.startswith("which_")
        else 0.5
    )


def rolling(name, d, z):
    """作為訓練偏移。正式的評分窗另外只用窗前資料擬合一個固定先驗。"""
    y = d.y.to_numpy(float)
    p = np.full(len(d), prior(name))
    bands = d.band.to_numpy()
    for block in np.unique(bands):
        tr = np.flatnonzero(bands < block)
        te = np.flatnonzero(bands == block)
        if len(tr):
            p[te] = z.predict(te, z.train(tr, y[tr]))
    return prob(p)
