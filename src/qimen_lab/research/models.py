"""不保存可執行的反序列化物件。人口模型用係數、結點與類目貢獻重建。"""

import numpy as np
from scipy.interpolate import BSpline
from scipy.special import expit, logit, softmax

from ..data.splits import NATAL
from .baseline import Population, ordinary, prior
from .sparse import PLAN
from .statistics import offset, prob


def json_safe(obj):
    if isinstance(obj, dict):
        return {str(k): json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [json_safe(v) for v in obj]
    if isinstance(obj, np.ndarray):
        return obj.tolist()
    if isinstance(obj, np.generic):
        return obj.item()
    return obj


def pack_population(model):
    # 分離地區與性別的獨熱欄。未知類別的原編碼恰為全零。
    coefs = model.fit.coef_
    raw = (
        coefs.shape[1] - model.regions.transform(np.array([[-99999, -99999]])).shape[1]
    )
    maps = []
    for pos, values in enumerate(model.regions.categories_):
        fields = np.full((len(values), 2), -99999)
        fields[:, pos] = values
        contribution = model.regions.transform(fields) @ coefs[:, raw:].T
        maps.append(
            {str(int(key)): v for key, v in zip(values, contribution, strict=True)}
        )
    spl = model.basis.bsplines_[0]
    return json_safe(
        dict(
            kind="population",
            spline=dict(t=spl.t, c=spl.c, k=spl.k),
            mean=model.scaler.mean_,
            sd=model.scaler.scale_,
            coef=coefs[:, :raw],
            intercept=model.fit.intercept_,
            shift=model.shift,
            classes=model.fit.classes_,
            maps=maps,
        )
    )


def unpack_population(obj, x, z):
    pars = obj["spline"]
    spline = BSpline(**pars)
    years = np.clip(x[:, 0], spline.t[spline.k], spline.t[-spline.k - 1])
    basis = spline(years)[:, :-1]
    a = np.column_stack(((x - obj["mean"]) / obj["sd"], basis))
    eta = a @ np.asarray(obj["coef"]).T + obj["intercept"] + obj["shift"]
    for j, m in enumerate(obj["maps"]):
        for key in np.unique(z[:, j]):
            if str(int(key)) in m:
                eta[z[:, j] == key] += m[str(int(key))]
    if eta.shape[1] == 1:
        p = expit(eta[:, 0])
        return np.column_stack([1 - p, p])
    return softmax(eta, axis=1)


def baseline_fit(name, d, *, categorical=False):
    if name in NATAL:
        target = d.role.to_numpy() if categorical else d.y.to_numpy()
        x, z = ordinary(d)
        model = Population.train(x, z, target, categorical=categorical)
        if model is None:
            if categorical:
                raise ValueError("類目數不足")
            return {"kind": "fixed", "value": float(prior(target))}
        obj = pack_population(model)
        obj.update(n=len(d), categorical=categorical)
        observed = unpack_population(obj, x, z)
        if categorical:
            reference = model.fit.predict_proba(model.transform(x, z))
            checked = observed
        else:
            reference = model.predict(x, z)
            checked = prob(observed[:, 1])
        if not np.allclose(reference, checked, atol=1e-11, rtol=1e-11):
            raise ValueError("普通模型序列化前後不一致")
        return obj
    if name in ("football", "market"):
        return {
            "kind": "consensus",
            "column": "closing" if name == "football" else "quote",
        }
    if name == "quake":
        return {"kind": "fixed", "value": 0.5}
    if name == "fomc":
        from sklearn.linear_model import LogisticRegression

        columns = ["lag", "momentum", "volatility"]
        m = LogisticRegression(alpha=1 / 0.02, max_iter=500).fit(d[columns], d.y)
        return dict(
            kind="finance",
            columns=columns,
            bias=float(m.intercept_[0]),
            coef=m.coef_[0].tolist(),
        )
    raise ValueError("未登記普通模型")


def baseline_predict(obj, d):
    if obj["kind"] == "population":
        p = unpack_population(obj, *ordinary(d))
        if not obj["categorical"]:
            return prob(p[:, 1])
        out = np.full((len(d), 10), 0.5)
        out[:, obj["classes"]] += p * obj["n"]
        return out / out.sum(axis=1, keepdims=True)
    if obj["kind"] == "fixed":
        return np.full(len(d), obj["value"])
    if obj["kind"] == "finance":
        return prob(expit(d[obj["columns"]].to_numpy() @ obj["coef"] + obj["bias"]))
    if obj["kind"] == "consensus":
        return prob(d[obj["column"]])
    raise ValueError("普通基準類型無效")


def tree_fit(ordinary_part, sky_part, y, p0):
    import lightgbm as lgb

    params = PLAN["r3"].copy()
    n = params.pop("rounds")
    params.pop("inputs")
    params["min_data_in_leaf"] = max(
        params.pop("min_leaf_floor"), int(params.pop("min_leaf_share") * len(y))
    )
    params.update(
        num_threads=1,
        force_col_wise=True,
        deterministic=True,
        boost_from_average=False,
        verbosity=-1,
    )
    X = np.column_stack((ordinary_part, sky_part)).astype(np.float32)
    data = lgb.Dataset(
        X, label=np.asarray(y), init_score=logit(prob(p0)), free_raw_data=True
    )
    model = lgb.train(params, data, num_boost_round=n)
    return model.model_to_string(num_iteration=n)


def tree_from_string(blob):
    import lightgbm as lgb

    return lgb.Booster(model_str=blob)


def tree_delta(model, ordinary_part, sky_part):
    X = np.column_stack((ordinary_part, sky_part)).astype(np.float32)
    if model.num_feature() != X.shape[1]:
        raise ValueError("星曆輸入欄數不符")
    return model.predict(X, raw_score=True, num_threads=1)


def tree_predict(blob, ordinary_part, sky_part, p0):
    return offset(p0, tree_delta(tree_from_string(blob), ordinary_part, sky_part))


def update_categories(prior_roles, binary):
    proles = np.asarray(prior_roles)
    p = prob(binary)
    if (
        proles.shape != (len(p), 10)
        or (proles <= 0).any()
        or not np.allclose(proles.sum(axis=1), 1)
    ):
        raise ValueError("職業先驗必須為十類正機率")
    other = proles[:, 1:]
    return np.column_stack(
        [p, other / other.sum(axis=1, keepdims=True) * (1 - p[:, None])]
    )
