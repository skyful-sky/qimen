"""在相同折、相同層置換。係數先從各自訓練窗估計，本模組不會再配適。"""

import numpy as np
from scipy.special import logit

from .controls import codes, permutations, strata
from .models import tree_delta, tree_from_string
from .sparse import PLAN
from .statistics import adjust, cluster_test, costs, metrics, offset, prob

PERMS = PLAN["validation"]["permutations"]


def comparisons(task):
    if "Tianji" in task.plan["fixed"]:
        return {
            "H2H-Tianji": ("R2-Tianji", "R2-Feixing"),
            "H2H-classic": ("R1-Tianji", "R1-Feixing"),
        }
    return task.extras.get("pairs", {})


def pvalue(null, actual):
    null = np.asarray(null)
    tol = 1e-9 * np.maximum(1, abs(np.asarray(actual)))
    return (1 + np.sum(null >= actual - tol, axis=0)) / (1 + len(null))


def score_placebo(resid, values, perms):
    """同一隨機排列等價於置換符號貢獻或逆置換殘差。使用雙精度及加一法。"""
    values = np.asarray(values, dtype=np.float64)
    centered = values - values.mean(axis=0)
    actual = resid @ centered
    null = np.empty((len(perms), values.shape[1]))
    for lo in range(0, len(perms), 100):
        ix = perms[lo : lo + 100]
        # 逆置換，與下方重新推論天文樹的正置換逐一對應。
        flipped = np.empty(ix.shape)
        flipped[np.arange(len(ix))[:, None], ix] = resid
        null[lo : lo + len(ix)] = flipped @ centered
    return pvalue(null, actual), actual, np.quantile(null, [0.025, 0.5, 0.975], axis=0)


def tree_placebo(resid, trees, ordinary, sky, perms):
    """只交換星曆，人口與普通基準留在原列。批次評估降低記憶體需求。"""
    null = np.zeros(len(perms))
    actual = 0.0
    for test, blob in trees:
        model = tree_from_string(blob)
        z = ordinary[test]
        actual += resid[test] @ tree_delta(model, z, sky[test])
        step = max(1, min(100, 100000 // len(test)))
        for lo in range(0, len(perms), step):
            ix = perms[lo : lo + step, test]
            out = tree_delta(model, np.tile(z, (len(ix), 1)), sky[ix.ravel()])
            null[lo : lo + len(ix)] += out.reshape(len(ix), len(test)) @ resid[test]
    return pvalue(null, actual), actual, np.quantile(null, [0.025, 0.5, 0.975])


def comparison(y, p, p0, blocks, placebo):
    out = metrics(y, p, p0)
    out.update(cluster_test(y, p, p0, blocks))
    out["identical"] = bool(np.allclose(p, p0, rtol=0, atol=1e-12))
    if out["identical"]:
        out.update(p=1.0, tost_p=1.0, equivalent=False)
    out.update(perm_p=float(placebo[0]), score=float(placebo[1]), null95=placebo[2])
    return out


def with_adjustment(reports):
    """按分區分族，將全部來源、路線與實際逐欄檢定併為同一校正分母。"""
    items = [
        s
        for r in reports.values()
        for block in ("models", "rules")
        for s in r[block].values()
    ]
    if not items:
        raise ValueError("沒有可檢驗項目")
    p = [s["p"] for s in items]
    tost = [s["tost_p"] for s in items]
    for s, h, q, t in zip(items, adjust(p), adjust(p, "bh"), adjust(tost), strict=True):
        s.update(holm=float(h), bh=float(q), tost_holm=float(t))
        s["pass"] = bool(
            not s["identical"]
            and h < 0.01
            and s["perm_p"] < 0.01
            and s["bss"] > 0
            and s["delta_ll"] > 0
        )
        s["equiv_adjusted"] = bool(t < 0.05 and not s["identical"])
    return len(items)


def evaluate(task, selected, pred, units, trees, *, progress=False):
    d = task.frame.iloc[selected]
    labels = d.y.to_numpy(float)
    base = prob(pred["T0"])
    residual = labels - base
    groups = codes(d.fold, strata(d, task.name))
    blocks = d.block.to_numpy()
    sizes = np.bincount(groups)
    perms = np.empty((PERMS, len(d)), dtype=np.int32)
    for k, r in enumerate(permutations(groups, PERMS, PLAN["seed"])):
        perms[k] = r
    report = {
        "baseline": metrics(labels, base, base, calibration=True),
        "models": {},
        "rules": {},
        "permutations": PERMS,
        "groups": len(sizes),
        "movable": int(sizes[sizes > 1].sum()),
    }
    pairs = comparisons(task)
    names = [k for k in pred if k not in ("T0", "R3-sky")]
    delta = {
        k: logit(prob(pred[k])) - (0 if k.startswith("R1-") else logit(base))
        for k in names
    }
    for key, (a, b) in pairs.items():
        delta[key] = logit(prob(pred[a])) - logit(prob(pred[b]))
    ids = [r.rule_id for r, a in zip(task.book.rules, task.active, strict=True) if a]
    names = list(delta)
    if units.shape != (len(d), len(task.book.rules)):
        raise ValueError("單欄評估陣列未對位")
    values = np.column_stack([*delta.values(), units[:, task.active]])
    if progress:
        print(task.name, "分層置換", len(d), values.shape[1], flush=True)
    pp, stat, ci = score_placebo(residual, values, perms)
    for j, key in enumerate(names):
        p, ref = (
            (pred[pairs[key][0]], pred[pairs[key][1]])
            if key in pairs
            else (pred[key], base)
        )
        report["models"][key] = comparison(
            labels, p, ref, blocks, (pp[j], stat[j], ci[:, j])
        )
    if progress:
        print(task.name, "物理對照重算", flush=True)
    astro = tree_placebo(
        residual, trees, task.ordinary[selected], task.sky[selected], perms
    )
    report["models"]["R3-sky"] = comparison(labels, pred["R3-sky"], base, blocks, astro)
    if "telemetry" in task.extras:
        from ..dynamic.negative import audit

        audit(task, selected, pred, report, groups, perms)
    del perms
    source = task.designs["standard"]
    freq = np.bincount(source.rows[selected], minlength=len(source.x))
    coverage = freq @ (abs(source.x[:, task.active]) > 1e-7)
    for i, key in enumerate(ids):
        j = i + len(names)
        p = offset(base, values[:, j])
        row = comparison(labels, p, base, blocks, (pp[j], stat[j], ci[:, j]))
        row["coverage_n"] = int(coverage[i])
        report["rules"][key] = row
    expected = {k for k in task.plan["trials"] if not k.startswith("UNIT-")}
    if expected != report["models"].keys() or set(ids) != {
        v for g in task.plan["units"].values() for v in g
    }:
        raise ValueError("事前假設與結果清單不符")
    return report


def agreement(y, p_a, p_b, p0, block):
    """檢查兩個模型並列勝負及配對的機率損失。"""
    a, b = costs(y, p_a)[1], costs(y, p_b)[1]
    return dict(
        win=int((a < b).sum()),
        tie=int((a == b).sum()),
        loss=int((a > b).sum()),
        test=cluster_test(y, p_a, p_b, block),
        brier0=float(costs(y, p0)[1].mean()),
    )
