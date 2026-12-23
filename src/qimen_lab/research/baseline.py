"""T0 只接受明列的普通統計特徵。特徵編碼及權重只在訓練資料估計。"""

from __future__ import annotations

from dataclasses import dataclass
import numpy as np
import pandas as pd
from scipy.special import logit, expit
from scipy.sparse import csr_matrix, hstack
from sklearn.linear_model import LogisticRegression
from sklearn.preprocessing import OneHotEncoder, SplineTransformer, StandardScaler

from ..data.splits import NATAL, folds
from .statistics import prob, metrics


def ordinary(d):
    """輸入只讀屬性白名單。完整年與觀測目標的固定年齡並列，防止以干支當年代代碼。"""
    day = pd.to_datetime(d.date.astype(str), format="%Y%m%d")
    year = day.dt.year.to_numpy(float)
    age = d.age.to_numpy(float)
    phase = 2 * np.pi * (day.dt.day_of_year.to_numpy() - 1) / 365.25
    x = [
        year,
        d.event_year.to_numpy(float) if "event_year" in d else age + year,
        age,
        np.sin(phase),
        np.cos(phase),
        np.sin(2 * phase),
        np.cos(2 * phase),
    ]
    if "multi" in d:
        x.append(d.multi.to_numpy(float))
    if "offset" in d:
        hour = (d.ts.to_numpy() + d.offset.to_numpy() * 60) % 86400 * 2 * np.pi / 86400
        x.extend([np.sin(hour), np.cos(hour), d.lat.to_numpy(), d.lon.to_numpy()])
    return np.column_stack(x), d[["region", "sex"]].to_numpy(int)


@dataclass
class Population:
    scaler: StandardScaler
    basis: SplineTransformer
    regions: OneHotEncoder
    fit: LogisticRegression
    shift: float

    def transform(self, x, z):
        return hstack(
            [
                csr_matrix(self.scaler.transform(x)),
                csr_matrix(self.basis.transform(x[:, 0:1])),
                self.regions.transform(z),
            ],
            format="csr",
        )

    def predict(self, x, z):
        return prob(
            expit(self.fit.decision_function(self.transform(x, z)) + self.shift)
        )

    @classmethod
    def train(cls, x, z, y, *, categorical=False):
        if len(np.unique(y)) < 2 or np.ptp(x[:, 0]) == 0:
            return None
        scaler = StandardScaler().fit(x)
        basis = SplineTransformer(
            n_knots=7, degree=3, include_bias=False, extrapolation="constant"
        ).fit(x[:, :1])
        regions = OneHotEncoder(handle_unknown="ignore", min_frequency=5).fit(z)
        obj = cls(
            scaler,
            basis,
            regions,
            LogisticRegression(alpha=1 / 0.3, max_iter=500, tol=1e-6),
            0.0,
        )
        X = obj.transform(x, z)
        w = np.exp2((x[:, 0] - x[:, 0].max()) / 10)
        obj.fit.fit(X, y, sample_weight=w)
        if categorical:
            return obj
        recent = x[:, 0] >= x[:, 0].max() - 2
        p = obj.fit.predict_proba(X[recent])[:, 1].mean()
        target = (y[recent].sum() + 100 * p) / (recent.sum() + 100)
        obj.shift = float(logit(prob(target)) - logit(prob(p)))
        return obj


def prior(y):
    return (np.sum(y) + 0.5) / (len(y) + 1)


def birth_forward(d):
    """以年為不可分割的最小測試窗，四個外窗用於彙總。年內不更新。"""
    x, z = ordinary(d)
    y = d.y.to_numpy()
    result = np.empty(len(y))
    years = d.block.to_numpy()
    for year in np.unique(years):
        tr = years < year
        te = years == year
        if tr.sum() < 100 or np.unique(x[tr, 0]).size < 5:
            result[te] = prior(y[tr])
        else:
            model = Population.train(x[tr], z[tr], y[tr])
            result[te] = model.predict(x[te], z[te]) if model else prior(y[tr])
    return prob(result)


def finance_fit_predict(train, test):
    fields = ["lag", "momentum", "volatility"]
    model = LogisticRegression(alpha=1 / 0.02, max_iter=500)
    if len(train) < 10 or train.y.nunique() < 2:
        return np.full(len(test), prior(train.y))
    scale = StandardScaler().fit(train[fields])
    model.fit(scale.transform(train[fields]), train.y)
    return prob(model.predict_proba(scale.transform(test[fields]))[:, 1])


def forecasts(name, d):
    """對每列建立嚴格在前的偏移量，初訓冷啟動只用既往先驗。"""
    if name == "occupation":
        p = occupation_forward(d, False)
    elif name in NATAL:
        p = birth_forward(d)
    elif name == "football":
        p = prob(d.closing)
    elif name == "market":
        p = prob(d.quote)
    elif name == "quake":
        p = np.full(len(d), 0.5)
    elif name == "fomc":
        p = np.full(len(d), 0.5)
        for block in sorted(d.block.unique()):
            cut = d.block == block
            p[cut] = finance_fit_predict(d[d.block < block], d[cut])
    else:
        raise ValueError("任務未登記")
    return p


def compare(name, d, p):
    fixed = np.full(len(d), 0.5)
    for tr, te in folds(d):
        fixed[te] = prior(d.iloc[tr].y)
    test = d.fold.to_numpy() >= 0
    y = d.y.to_numpy()
    res = {}
    for m, v in [("T0-Rand", np.full(len(d), 0.5)), ("T0-Freq", fixed), ("T0-Stat", p)]:
        res[m] = metrics(y[test], v[test], p[test], calibration=(m == "T0-Stat"))
    if name == "football":
        ok = test & d.opening.notna().to_numpy()
        res["T0-Open"] = metrics(y[ok], d.opening.to_numpy()[ok], p[ok])
        ok = test & d.lat.notna().to_numpy()
        res["T0-Geo"] = metrics(y[ok], p[ok], p[ok])
    res["folds"] = {str(k): metrics(y[ix], p[ix]) for k, (_, ix) in enumerate(folds(d))}
    return res


def categories(model, x, z, n, k=10):
    """多項模型未見的職稱仍保留有限機率。Jeffreys 平滑只取決於訓練筆數。"""
    raw = model.fit.predict_proba(model.transform(x, z))
    acc = np.full((len(x), k), 0.5)
    acc[:, model.fit.classes_.astype(int)] += n * raw
    return acc / acc.sum(axis=1, keepdims=True)


def occupation_forward(d, categorical):
    x, z = ordinary(d)
    y = d.role.to_numpy() if categorical else d.y.to_numpy()
    result = np.full((len(d), 10), 0.1) if categorical else np.full(len(d), 0.5)
    initial = np.flatnonzero(d.fold.to_numpy() < 0)
    # 初訓列偏移量來自較早世代的三個內窗。最早的冷啟動列維持無資訊先驗。
    windows = [
        (initial[a], initial[b]) for a, b in folds(d.iloc[initial], inner=True)
    ] + list(folds(d))
    for train, test in windows:
        model = Population.train(x[train], z[train], y[train], categorical=categorical)
        if model:
            result[test] = (
                categories(model, x[test], z[test], len(train))
                if categorical
                else model.predict(x[test], z[test])
            )
    return result


def categorical_metrics(y, p):
    y = np.asarray(y, dtype=int)
    if (p <= 0).any() or not np.allclose(p.sum(axis=1), 1):
        raise ValueError("多類機率不正規")
    from .statistics import reliability

    win = p.argmax(axis=1)
    correct = win == y
    table = reliability(correct, p.max(axis=1))
    return dict(
        n=len(p),
        logloss=float(-np.log(p[np.arange(len(y)), y]).mean()),
        brier=float(((np.eye(p.shape[1])[y] - p) ** 2).sum(axis=1).mean()),
        top1=float(correct.mean()),
        top1_ece=sum(t["n"] * abs(t["pred"] - t["obs"]) for t in table) / len(y),
        class_counts=np.bincount(y, minlength=p.shape[1]).tolist(),
    )
