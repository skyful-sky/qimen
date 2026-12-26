"""多領域巢狀向前估計。選擇函式只接收訓練指標，融合只接收較早折外輸出。"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..fusion.stack import agreement, fit_stack, gate_fit, infer
from ..natal.domain_rules import SCHOOLS, book
from ..research.models import tree_fit, tree_predict
from ..research.sparse import KO, PARAM, Design, fit, knockoff_q, single_terms
from ..research.statistics import costs
from ..research.study import concise, dense
from ..vault import ensure
from .baseline import controls, rolling
from .matrix import shifted, take
from .partition import indices, inner
from .protocol import PLAN, STACK_INPUTS, VOTERS, mask, registered


@dataclass
class Study:
    name: str
    frame: object
    z: object
    ordinary: np.ndarray
    real: object
    placebo: object
    groups: np.ndarray
    p0: np.ndarray | None


def view(name, d, *, training=False, external=False):
    if training:
        ensure(d.fold.max() < 4 and not external, "禁止以非發現資料擬合")
    z = controls(d)
    real = take(name, d, external=external)
    alt = None if external else take(name, shifted(d))
    return Study(
        name,
        d,
        z,
        z.ordinary,
        real,
        alt,
        np.array([r.family for r in book().rules]),
        rolling(name, d, z) if training else None,
    )


def learn_sparse(t, tr, y, tag):
    return fit(t.real.design, tr, y, t.p0[tr], t.groups, mask(t.name, tag))


def choose(t, tr):
    candidates = registered()[t.name]["candidates"]
    ensure(len(candidates) <= PLAN["conditions"]["early_stop"], "超過搜尋上限")
    cv = {k: [] for k in candidates}
    for train, test in inner(t.frame, tr):
        y = t.frame.iloc[train].y.to_numpy(float)
        base = t.z.predict(test, t.z.train(train, y))
        actual = t.frame.iloc[test].y.to_numpy(float)
        for k in candidates:
            fitted = learn_sparse(t, train, y, k)
            p = t.real.design.predict(fitted, test, base)
            loss, bs = costs(actual, p)
            cv[k].append([len(test), float(loss.sum()), float(bs.sum())])

    def key(k):
        n, ll, b = np.sum(cv[k], axis=0)
        return b / n, ll / n, candidates.index(k)

    return min(candidates, key=key), cv


def screen(t, tr, y, tag):
    """以同年季移日的整盤作替身，兩側用相同懲罰，各自標準化。"""
    select = mask(t.name, tag)
    x = t.real.design
    a = t.placebo.design
    active = np.flatnonzero(select)
    left = x.x[np.ix_(x.rows[tr], active)]
    right = a.x[np.ix_(a.rows[tr], active)]
    paired = Design.plain(np.column_stack([left, right]))
    g = t.groups[active]
    groups = np.r_[g, np.char.add("N-", g)]
    p0 = t.p0[tr]
    aug = fit(paired, np.arange(len(tr)), y, p0, groups, np.ones(len(groups), bool))
    weights = abs(aug["coef"]) * np.maximum(
        np.std(paired.x, axis=0, dtype=float), PARAM["floor_sd"]
    )
    w = np.zeros(len(t.groups))
    w[active] = weights[: len(g)] - weights[len(g) :]
    q = knockoff_q(w)
    blocks = t.frame.iloc[tr].block.to_numpy()
    center, beta, bounds = single_terms(x, tr, y, p0, blocks)
    dead = np.max(abs(bounds), axis=0) <= KO["equivalence_logodds"]
    keep = select & (q <= KO["q"]) & ~dead
    reduced = fit(x, tr, y, p0, t.groups, keep)
    audit = dict(
        w=w, q=q, selected=keep, interval=bounds, equivalent=dead, gap=aug["gap"]
    )
    return concise(reduced), audit, dict(center=center, beta=beta)


def train(t, tr):
    ensure(t.p0 is not None and t.frame.fold.max() < 4, "未開放訓練")
    y = t.frame.iloc[tr].y.to_numpy(float)
    chosen, cv = choose(t, tr)
    tags = [*SCHOOLS, *registered()[t.name]["candidates"]]
    weights = {"R2-" + k: concise(learn_sparse(t, tr, y, k)) for k in tags}
    weights["R2-nested"] = weights["R2-" + chosen]
    weights["R2-KO"], ko, single = screen(t, tr, y, chosen)
    tree = tree_fit(t.ordinary[tr], t.real.sky[tr], y, t.p0[tr])
    return dict(
        source=t.name,
        baseline=t.z.train(tr, y),
        sparse=weights,
        tree=tree,
        choice=chosen,
        inner=cv,
        knockoff=ko,
        single=single,
        n=len(tr),
        last_block=int(t.frame.iloc[tr].block.max()),
    )


def meta(pred, previous, y):
    base = fit_stack(pred, STACK_INPUTS, previous, y)
    conf = agreement(pred, VOTERS)
    gate = gate_fit(conf[previous], pred["R4-Stack"][previous], y)
    return dict(base=base, voters=VOTERS, gate=gate, augmented=False)


def predict(t, model, ix, *, placebo=False, units=True):
    """純推論。沒有讀取 t.frame 中的任何結果欄。"""
    ensure(model["source"] == t.name, "模型與目標不相符")
    data = t.placebo if placebo else t.real
    base = t.z.predict(ix, model["baseline"])
    scores = {"T0": base, **{k: v[ix] for k, v in data.classic.items()}}
    for key, w in model["sparse"].items():
        scores[key] = data.design.predict(dense(w, len(t.groups)), ix, base)
    scores["R3-sky"] = tree_predict(model["tree"], t.ordinary[ix], data.sky[ix], base)
    more, attrs = infer(model["fusion"], scores)
    scores.update(more)
    ensure(
        set(scores) == {"T0", *registered()[t.name]["predictions"]}
        and all(
            np.all(np.isfinite(v)) and np.all((v > 0) & (v < 1))
            for v in scores.values()
        ),
        "機率或模型有缺",
    )
    if not units:
        return scores, attrs, None
    w = model["single"]
    u = data.design.x[data.design.rows[ix]].copy()
    u -= np.asarray(w["center"], np.float32)
    u *= np.asarray(w["beta"], np.float32)
    return scores, attrs, u


def compact(k, model):
    return dict(
        fold=k,
        n=model["n"],
        last=model["last_block"],
        choice=model["choice"],
        inner=model["inner"],
        nonzero={k: len(v["at"]) for k, v in model["sparse"].items()},
        solver_max_gap=max(v["gap"] for v in model["sparse"].values()),
        fusion=model["fusion"],
        knockoff_selected=int(model["knockoff"]["selected"].sum()),
    )


def crossfit(t):
    d = t.frame
    keep = np.flatnonzero(d.fold.to_numpy() >= 0)
    loc = np.full(len(d), -1, int)
    loc[keep] = np.arange(len(keep))
    names = ["T0", *registered()[t.name]["predictions"]]

    # 當前與未來折之外的空欄不傳給擬合，亦不容許被當成既有預測。
    def empty():
        return {k: np.full(len(keep), 0.5) for k in names}

    pred, control = empty(), empty()
    units = np.zeros((len(keep), len(t.groups)), np.float32)
    null = np.zeros_like(units)
    attrs = {}
    done = np.zeros(len(keep), bool)
    details = []
    trees = []
    for k, (tr, te) in enumerate(indices(d)):
        print(t.name, "外窗", k + 1, len(tr), len(te), flush=True)
        idx = loc[te]
        previous = np.flatnonzero(done)
        ensure(
            np.all(np.isin(keep[previous], tr)) and not done[idx].any(),
            "未來折誤入融合",
        )
        model = train(t, tr)
        model["fusion"] = meta(pred, previous, d.iloc[keep[previous]].y.to_numpy(float))
        for is_null, table, values in [(False, pred, units), (True, control, null)]:
            result, flags, single = predict(t, model, te, placebo=is_null)
            values[idx] = single
            for key in names:
                table[key][idx] = result[key]
            if not is_null:
                for key, a in flags.items():
                    attrs.setdefault(key, np.empty(len(keep), a.dtype))[idx] = a
        done[idx] = True
        details.append(compact(k, model))
        trees.append((idx, model["tree"]))
    ensure(done.all(), "缺折外預測")
    final = train(t, np.arange(len(d)))
    final["fusion"] = meta(pred, np.arange(len(keep)), d.iloc[keep].y.to_numpy(float))
    return final, details, (keep, pred, control, units, null, attrs, trees)
