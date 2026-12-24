"""以較早的折外預測校準。輸入為每位對象的機率，基準對數勝算保持固定。"""

from dataclasses import dataclass
from datetime import datetime

import numpy as np
from scipy.optimize import minimize
from scipy.special import entr, expit, logit
from sklearn.isotonic import IsotonicRegression

from ..research.availability import known_at_close
from ..research.statistics import offset, prob
from .protocol import PLAN, families, levels

PARAM = PLAN["fusion"]


def voters(name):
    return ["R2-" + v for v in families(name)] + ["R3-sky"]


def as_matrix(pred, keys):
    if any(k.startswith(("ENV-", "INC-")) for k in keys):
        raise ValueError("不准併入外應")
    return np.column_stack([prob(pred[k]) for k in keys])


def agreement(pred, keys):
    values = as_matrix(pred, keys)
    votes = np.mean((values > 0.5) + 0.5 * (values == 0.5), axis=1)
    entropy = (entr(votes) + entr(1 - votes)) / np.log(2.0)
    return np.clip((1 - entropy) * np.mean(abs(2 * values - 1), axis=1), 0, 1)


def fit_stack(pred, keys, ix, y):
    n = len(ix)
    if n != len(y):
        raise ValueError("融合目標未對位")
    if n < PARAM["minimum_rows"]:
        return dict(keys=keys, beta=np.zeros(len(keys)), n=n, cold=True)
    x = as_matrix(pred, keys)[ix]
    anchor = logit(prob(pred["T0"])[ix])
    delta = logit(x) - anchor[:, None]

    def objective(b):
        linear = anchor + delta @ b
        ridge = PARAM["ridge"]
        loss = np.mean(np.logaddexp(0, linear) - y * linear) + 0.5 * ridge * b.dot(b)
        grad = delta.T @ (expit(linear) - y) / n + ridge * b
        return loss, grad

    result = minimize(
        objective,
        np.zeros(len(keys)),
        method="SLSQP",
        jac=True,
        bounds=[(0, PARAM["slope_cap"])] * len(keys),
        constraints=[
            {
                "type": "ineq",
                "fun": lambda b: 1.0 - b.sum(),
                "jac": lambda b: -np.ones_like(b),
            }
        ],
        options={"ftol": 1e-13, "maxiter": 500},
    )
    if not result.success or np.min(result.x) < -1e-7 or result.x.sum() > 1.0000001:
        raise ArithmeticError("非負融合未收斂")
    beta = np.maximum(result.x, 0)
    beta /= max(1.0, beta.sum())
    return dict(
        keys=keys,
        n=n,
        beta=beta,
        cold=False,
        iterations=result.nit,
        objective=result.fun,
    )


def predict_stack(model, pred):
    values = as_matrix(pred, model["keys"])
    beta = np.asarray(model["beta"])
    if np.any(beta < 0) or beta.sum() > 1 + 1e-9:
        raise ValueError("不合法的堆疊權重")
    base = prob(pred["T0"])
    if not beta.any():
        return base
    delta = logit(values) - logit(base)[:, None]
    return offset(base, delta @ beta)


def correctness(p, y):
    return np.where(p == 0.5, 0.5, (p > 0.5) == y).astype(float)


def gate_fit(confidence, p, y):
    if len(y) < PARAM["minimum_rows"]:
        return dict(cold=True, n=len(y), threshold=1.0)
    valid = np.isfinite(confidence) & np.isfinite(p)
    if not np.all(valid):
        raise ValueError("既往折外校準不完整")
    iso = IsotonicRegression(out_of_bounds="clip").fit(confidence, correctness(p, y))
    cut = np.quantile(confidence, 1 - PLAN["consensus"]["target"], method="higher")
    return dict(
        cold=False,
        threshold=cut,
        n=len(y),
        knots=iso.X_thresholds_,
        rates=iso.y_thresholds_,
    )


def meta_fit(name, pred, train, y, earlier):
    main = levels(name)
    inputs = main + [k for k in ("R4-RuleFit", "R4-EBM") if k in pred]
    base = fit_stack(pred, main, train, y)
    mix = fit_stack(pred, inputs, train, y) if main != inputs else base
    channels = voters(name)
    confidence = agreement(pred, channels)
    gate = gate_fit(confidence[train], earlier[train], y)
    return dict(
        base=base, mix=mix, voters=channels, gate=gate, augmented=main != inputs
    )


def infer(frozen, pred):
    primary = predict_stack(frozen["base"], pred)
    mix = predict_stack(frozen["mix"], pred) if frozen["augmented"] else primary
    conf = agreement(pred, frozen["voters"])
    model = frozen["gate"]
    if model["cold"]:
        calibrated = np.maximum(mix, 1 - mix)
        call = np.zeros(len(mix), bool)
    else:
        calibrated = np.interp(conf, model["knots"], model["rates"])
        call = (conf >= model["threshold"]) & (conf > 0)
    out = {"R4-Stack": primary, "R4-Gated": np.where(call, mix, pred["T0"])}
    if frozen["augmented"]:
        out["R4-Augmented"] = mix
    return out, dict(confidence=conf, reliability=calibrated, call=call)


def run_windows(name, d, pred):
    """從較早折外窗向前推，不能用當折預測學習權重或同折命中率。"""
    predictions = {}
    confidence = {}
    details = []
    early = np.full(len(d), np.nan)
    seen = np.zeros(len(d), int)
    for fold in range(4):
        te = np.flatnonzero(d.fold.to_numpy() == fold)
        tr = np.flatnonzero(d.fold.to_numpy() < fold)
        if len(tr):
            past = d.iloc[tr]
            if "settled" in d:
                valid = (
                    past.groupby("parent").settled.transform("max")
                    < d.iloc[te].ts.min()
                )
                tr = tr[valid.to_numpy()]
            if d.iloc[tr].block.max() >= d.iloc[te].block.min() or not set(
                d.iloc[tr].uid
            ).isdisjoint(d.iloc[te].uid):
                raise ValueError("融合時間或群組穿越")
        fit = meta_fit(name, pred, tr, d.iloc[tr].y.to_numpy(), early)
        current, attrs = infer(fit, {k: v[te] for k, v in pred.items()})
        for tgt, src in ((predictions, current), (confidence, attrs)):
            for key, value in src.items():
                tgt.setdefault(key, np.empty(len(d), dtype=value.dtype))[te] = value
        early[te] = current.get("R4-Augmented", current["R4-Stack"])
        seen[te] += 1
        details.append(dict(fold=fold, train=len(tr), test=len(te), model=fit))
    if not np.all(seen == 1):
        raise ValueError("融合折外覆蓋有誤")
    train = known_at_close(d)
    final = meta_fit(name, pred, train, d.iloc[train].y.to_numpy(), early)
    return predictions, confidence, details, final


@dataclass(frozen=True)
class DatedEvidence:
    target_id: str
    observed_at: datetime
    probability: float
    prior: float


def dual(natal, horary, *, independent=False):
    """已驗證的同人同事件、給定結果條件獨立時，於共同先驗加兩個似然比。"""
    if not independent or not all(
        isinstance(v, DatedEvidence) for v in (natal, horary)
    ):
        raise ValueError("需要兩個有觀測時刻且具獨立性依據的來源")
    if (
        not natal.target_id
        or natal.target_id != horary.target_id
        or natal.prior != horary.prior
    ):
        raise ValueError("須為同一事件與同一先驗")
    for v in (natal, horary):
        if (
            not isinstance(v.observed_at, datetime)
            or v.observed_at.utcoffset() is None
            or not (0 < v.prior < 1 and 0 < v.probability < 1)
        ):
            raise ValueError("需要帶時區的觀測時刻與有效機率")
    if natal.observed_at >= horary.observed_at:
        raise ValueError("動態時刻須晚於出生時刻")
    anchor = logit(natal.prior)
    return float(
        expit(
            anchor
            + (logit(natal.probability) - anchor)
            + (logit(horary.probability) - anchor)
        )
    )
