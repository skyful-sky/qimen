"""融合的折外矩陣、留出與終期共用的純推論入口。"""

import json
from functools import lru_cache

import numpy as np
import pandas as pd
from scipy.special import logit

from ..data.common import store
from ..data.splits import RESTRICT, ROOT, encode
from ..research.controls import codes, permutations, strata, with_offsets
from ..research.evaluation import comparison, score_placebo
from ..research.execution import load_oof, save
from ..research.statistics import metrics, offset, prob
from ..vault import ensure, sha256
from .audit import correlations, curve, direction, specificity
from .mining import apply_rules
from .protocol import (
    MODELS,
    PLAN,
    PREREG,
    PROPOSALS,
    REPORTS,
    check_registered,
    dates,
    design,
    require_phase,
)
from .stack import infer, run_windows

TEST = PLAN["tests"]


@lru_cache(maxsize=1)
def rules():
    ref = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())["gates"]["G2-C"][
        "proposal_sha256"
    ]
    ensure(sha256(PROPOSALS) == ref, "殘差提案異動")
    return json.loads(PROPOSALS.read_bytes())


def path(name):
    return (
        RESTRICT if name == "cura" else ROOT / "data"
    ) / f"oof/fusion/{name}.parquet"


def locked_model(name):
    return json.loads((MODELS / f"{name}.json").read_bytes())["final"]


def proposed(name, x, p, *, unit):
    if name not in rules():
        ensure(name == "fomc", "缺少殘差條件")
        return {}, np.zeros((len(x), 0), np.float32)
    return apply_rules(rules()[name], x, p, unit=unit)


def forecast_fused(task, pred, *, unit=False):
    g = task.designs["standard"]
    x = g.x[g.rows]
    return forecast_array(task.name, x, pred, unit=unit)


def forecast_array(name, x, pred, *, unit=False):
    """不取目標，亦不取事件識別碼或量測。"""
    base = prob(pred["T0"])
    extra, delta = proposed(name, x, base, unit=unit)
    more, attrs = infer(locked_model(name), {**pred, **extra})
    return {**extra, **more}, attrs, delta


def evaluate(d, pred, units, groups, unit_ids, eras, *, terminal=False):
    """固定兩個模型間的對數勝算差，同折同層置換，不用此處的資料重新擬合。"""
    y = d.y.to_numpy(float)
    b = prob(pred["T0"])
    resid = y - b
    names = [k for k in pred if k != "T0"]
    ensure(units.shape == (len(y), len(unit_ids)), "候選數不符")
    v = np.column_stack([*[logit(prob(pred[k])) - logit(b) for k in names], units])
    order = codes(d.fold, groups)
    pi = np.empty((TEST["permutations"], len(d)), np.int32)
    for j, ix in enumerate(permutations(order, len(pi), PLAN["seed"])):
        pi[j] = ix
    pp, score, limits = score_placebo(resid, v, pi)
    del pi
    min_rows = TEST["min_period"]
    blocks = d.block.to_numpy()
    periods, stability = direction(units, resid, eras, min_rows)
    _, wins = direction(units, resid, d.fold.to_numpy(), 1)
    models, terms = {}, {}
    for j, k in enumerate(names + unit_ids):
        is_model = j < len(names)
        p = pred[k] if is_model else offset(b, v[:, j])
        c = comparison(y, p, b, blocks, (pp[j], score[j], limits[:, j]))
        if is_model:
            models[k] = c
        else:
            i = j - len(names)
            c.update(
                decades=len(periods),
                positive_decades=int(stability[i]),
                wins=int(wins[i]),
            )
            if not terminal:
                c["stable"] = bool(
                    wins[i] >= 3
                    and len(periods) >= 2
                    and stability[i] >= TEST["stability"] * len(periods)
                )
            terms[k] = c
    count = np.bincount(order)
    return dict(
        baseline=metrics(y, b, b, calibration=True),
        models=models,
        rules=terms,
        periods=periods,
        permutations=TEST["permutations"],
        movable=int(count[count > 1].sum()),
        groups=len(count),
    )


def execute(name):
    require_phase()
    plan = json.loads(PREREG.read_bytes())[name]
    spec = rules().get(name, {})
    unit_ids = [r["rule_id"] for r in spec.get("rules", [])]
    ids = [f"G2C-{name}-{k}" for k in [*plan["models"], *unit_ids, "AUDIT"]]
    check_registered(ids)
    target = REPORTS / f"{name}.json"
    ensure(not target.exists(), "禁止重複評估")
    print(name, "讀取較早窗的折外預測", flush=True)
    src = with_offsets(name)
    full = load_oof(name, src)
    existing = {
        k: full[k].to_numpy() for k in full if not k.startswith(("ENV-", "INC-"))
    }
    ix = np.flatnonzero(src.fold.to_numpy() >= 0)
    d = src.iloc[ix].reset_index(drop=True)
    if spec:
        ensure(spec["last_block"] < d.block.min(), "初段提案超出時間")
    x = design(name, src)[ix]
    out, units = proposed(name, x, existing["T0"], unit=True)
    fused, attrs, detail, final = run_windows(name, d, {**existing, **out})
    outcomes = {**out, **fused}
    ensure(set(outcomes) == set(plan["models"]), "融合登記與實際模型不同")
    pred = {"T0": existing["T0"], **outcomes}
    print(name, "開始分層檢驗", len(d), len(unit_ids), flush=True)
    result = evaluate(d, pred, units, strata(d, name), unit_ids, dates(name, d))
    main = pred.get("R4-Augmented", pred["R4-Stack"])
    result["selective"] = curve(d.y, main, pred["T0"], attrs, d.fold.to_numpy())
    result["association"] = correlations(name, d, {**existing, **fused})
    result["directional"] = specificity(name, d, x)
    blob = encode(pd.DataFrame(dict(fold=d.fold, **pred, **attrs)))
    ensure(len(blob) < 10_000_000, "融合機率檔超出上限")
    store(path(name), blob)
    f = MODELS / f"{name}.json"
    save(f, dict(source=name, folds=detail, final=final))
    result["model_sha256"] = sha256(f)
    result["oof_sha256"] = sha256(path(name))
    save(target, result)
    print(name, "完成", len(result["models"]), len(result["rules"]), flush=True)
