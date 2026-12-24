"""在第一個驗證窗之前取候選。FAST 初篩不刪除多重檢定分母中的欄位對。"""

from itertools import combinations
from math import ceil, sqrt

import numpy as np

from ..data.splits import NATAL
from ..research.statistics import offset, prob
from ..vault import ensure
from .protocol import PLAN, book

PARAM = PLAN["mining"]
SEED = PLAN["seed"]


def columns(c, x):
    """觀測值最多只有兩側各 24 個位置。每輪每個條件族各取一欄。"""
    ranked = {k: [] for k in c.count}
    for j, r in enumerate(c.rules):
        v, n = np.unique(x[:, j], return_counts=True)
        if len(v) < 2:
            continue
        a = np.abs(n.cumsum()[:-1] / len(x) - 0.5)
        k = a.argmin()
        ranked[r.family].append((float(a[k]), j, float((v[k] + v[k + 1]) / 2)))
    selected = []
    queues = [sorted(v) for v in ranked.values()]
    while any(queues):
        for v in queues:
            if v:
                _, j, t = v.pop(0)
                selected.append(dict(id=c.rules[j].rule_id, column=j, cut=t))
                if len(selected) >= PARAM["max_features"]:
                    return selected
    return selected


def binary(x, cols):
    return np.column_stack([x[:, c["column"]] > c["cut"] for c in cols]).astype(np.int8)


def apply_path(b, path):
    good = np.ones(len(b), bool)
    for j, z in path:
        good &= b[:, j] == z
    return good


def tree_paths(b, resid, min_leaf):
    from sklearn.ensemble import GradientBoostingRegressor

    g = GradientBoostingRegressor(
        n_estimators=PARAM["trees"],
        learning_rate=PARAM["rate"],
        max_depth=PARAM["depth"],
        min_samples_leaf=min_leaf,
        subsample=PARAM["subsample"],
        random_state=SEED,
    ).fit(b, resid)
    leaves = []
    for tree_index, est in enumerate(g.estimators_[:, 0]):
        tree = est.tree_

        def visit(i, path):
            if tree.children_left[i] < 0:
                leaves.append(dict(tree=tree_index, leaf=i, path=path))
                return
            j = tree.feature[i]
            ensure(0 <= tree.threshold[i] < 1, "樹分割點不符二分欄")
            visit(int(tree.children_left[i]), path + [(int(j), 0)])
            visit(int(tree.children_right[i]), path + [(int(j), 1)])

        visit(0, [])
    return leaves


def pair_code(b, pair):
    return b[:, pair[0]] * 2 + b[:, pair[1]]


def boosting(b, r, minimum):
    from interpret.glassbox import ExplainableBoostingRegressor
    from interpret.utils import measure_interactions

    pairs = list(combinations(range(b.shape[1]), 2))
    kinds = ["continuous"] * b.shape[1]
    scores = measure_interactions(
        b,
        r,
        interactions=pairs,
        feature_types=kinds,
        objective="rmse",
        max_interaction_bins=4,
        min_samples_leaf=minimum,
    )
    ranks = {tuple(int(k) for k in pair): float(score) for pair, score in scores}
    ensure(set(ranks) == set(pairs), "FAST 欄位數不同")
    best = sorted(ranks, key=lambda k: (-ranks[k], k))[: PARAM["ebm_terms"]]
    m = ExplainableBoostingRegressor(
        feature_types=kinds,
        interactions=best,
        max_bins=4,
        max_interaction_bins=4,
        max_rounds=PARAM["rounds"],
        learning_rate=PARAM["rate"],
        validation_size=0,
        outer_bags=1,
        inner_bags=0,
        early_stopping_rounds=0,
        smoothing_rounds=0,
        interaction_smoothing_rounds=0,
        min_samples_leaf=minimum,
        n_jobs=1,
        random_state=SEED,
    ).fit(b, r)
    terms = m.eval_terms(b)
    tables = []
    for i, pair in enumerate(m.term_features_):
        if len(pair) != 2:
            continue
        code = pair_code(b, pair)
        grid = np.zeros(4)
        for k in range(4):
            vals = terms[code == k, i]
            if len(vals):
                ensure(np.ptp(vals) < 1e-10, "二分條件內應有一致的提升分數")
                grid[k] = vals[0]
        tables.append(dict(pair=list(pair), table=grid))
    ensure(len(tables) == len(best), "提升交互項數異常")
    return ranks, tables


def pure_pair(code, w, minimum):
    """四格對比對訓練 Fisher 權重的兩個主項及截距同時正交。"""
    counts = np.bincount(code, minlength=4)
    mass = np.bincount(code, weights=w, minlength=4)
    values = np.zeros(4)
    if counts.min() >= minimum and mass.min() > 0:
        values = np.array([1, -1, -1, 1]) * mass.min() / mass
    return values, counts


def slope(x, r, w):
    beta = float(x @ r / ((x * x) @ w + PARAM["ridge"]))
    return float(np.clip(beta, -PARAM["cap"], PARAM["cap"]))


def mine(name, x, y, p):
    from sklearn.linear_model import Lasso

    c = book(name in NATAL)
    size = len(y)
    ensure(size == len(x) == len(p) and size >= PARAM["minimum_rows"], "不適合發掘")
    r = np.asarray(y, float) - prob(p)
    w = prob(p) * (1 - prob(p))
    minimum = max(PARAM["min_leaf"], ceil(PARAM["support"] * size))
    selected = columns(c, x)
    b = binary(x, selected)
    fast, tables = boosting(b, r, minimum)
    # 在同一 Fisher 內積下剔除提升表可能殘留的截距及兩個主項。
    for item in tables:
        code = pair_code(b, item["pair"])
        contrast, _ = pure_pair(code, w, minimum)
        u = contrast[code]
        divisor = (u * u) @ w
        item["table"] = contrast * (
            u @ (w * item["table"][code]) / divisor if divisor > 0 else 0.0
        )
    paths = tree_paths(b, r, minimum)
    h = np.column_stack([apply_path(b, leaf["path"]) for leaf in paths]).astype(float)
    alpha = PARAM["lasso"] * sqrt(PARAM["reference_n"] / size)
    m = Lasso(
        alpha=alpha, fit_intercept=True, max_iter=5000, tol=1e-6, random_state=SEED
    ).fit(h, r)
    ensure(m.n_iter_ < 5000, "葉路徑 L1 未收斂")
    items = []

    def record(method, idx, condition, coef, spec):
        rid = ("FP" if method == "FAST" else "RF") + f"{idx + 1:03d}"
        items.append(
            dict(
                rule_id=rid,
                system="殘差交互",
                school=method,
                source_ref="configs/fusion_plan.json#mining",
                target_domain=name,
                default_polarity=int(np.sign(coef)),
                condition=condition,
                beta=coef,
                **spec,
            )
        )

    for i, (key, score) in enumerate(sorted(fast.items())):
        code = pair_code(b, key)
        values, counts = pure_pair(code, w, minimum)
        beta = slope(values[code], r, w)
        condition = " × ".join(
            f"{selected[k]['id']}>{selected[k]['cut']:.9g}" for k in key
        )
        record(
            "FAST",
            i,
            condition,
            beta,
            dict(pair=list(key), table=values, count=counts, fast=score),
        )
    for i, leaf in enumerate(paths):
        v = h[:, i]
        center = w @ v / w.sum()
        beta = slope(v - center, r, w)
        condition = (
            " 且 ".join(
                f"{selected[k]['id']}"
                + (">" if z else "≤")
                + f"{selected[k]['cut']:.9g}"
                for k, z in leaf["path"]
            )
            or "全體常數"
        )
        record(
            "RuleFit",
            i,
            condition,
            beta,
            dict(**leaf, center=center, count=int(v.sum()), lasso=m.coef_[i]),
        )
    return dict(
        source=name,
        n=size,
        min_leaf=minimum,
        columns=selected,
        scale=w.mean(),
        rules=items,
        ebm=tables,
        rulefit_intercept=m.intercept_,
        lasso=alpha,
    )


def apply_rules(spec, x, p, *, unit=True):
    """模型只含條件、葉路徑及二分格分數，不需要反序列化程式。"""
    b = binary(x, spec["columns"])
    score = np.zeros(len(x))
    for item in spec["ebm"]:
        score += np.asarray(item["table"])[pair_code(b, item["pair"])]
    pred = np.full(len(x), spec["rulefit_intercept"], float)
    out = np.empty((len(x), len(spec["rules"])), np.float32) if unit else None
    for j, r in enumerate(spec["rules"]):
        if r["school"] == "FAST":
            if not unit:
                continue
            h = np.asarray(r["table"])[pair_code(b, r["pair"])]
        else:
            good = apply_path(b, r["path"])
            pred += r["lasso"] * good
            h = good - r["center"]
        if unit:
            out[:, j] = h * r["beta"]

    def calibrated(arr):
        return offset(p, np.clip(arr / spec["scale"], -PARAM["cap"], PARAM["cap"]))

    return {"R4-EBM": calibrated(score), "R4-RuleFit": calibrated(pred)}, out
