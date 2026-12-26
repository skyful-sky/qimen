"""固定折外或時外輸出後才進行兩種負控制，保留全部登記對比。"""

from __future__ import annotations

import hashlib

import numpy as np
from scipy.special import logit

from ..fusion.audit import association, curve
from ..natal.domain_rules import book
from ..research.controls import codes, permutations
from ..research.evaluation import comparison, pvalue, score_placebo
from ..research.models import tree_delta, tree_from_string
from ..research.statistics import costs, metrics, offset, prob
from ..terminal.inference import binary_pairs
from ..vault import ensure
from .protocol import PLAN, VOTERS, mask, registered

B = PLAN["conditions"]["permutations"]
SEED = PLAN["seed"]
QUANTILES = [0.025, 0.5, 0.975]


def commitment(pred, control, units, null, attrs):
    """以固定次序承諾兩組機率、逐條增量及棄判決策。不保存逐人輸出。"""
    digest = hashlib.sha256()
    for i, block in enumerate((pred, control, {"real": units, "shift": null}, attrs)):
        for key, value in sorted(block.items()):
            a = np.asarray(value, dtype="<f8")
            ensure(np.isfinite(a).all(), "有缺失的預測")
            digest.update(f"{i}/{key}/{a.shape}\n".encode())
            digest.update(a.tobytes())
    return digest.hexdigest()


def strata(d):
    columns = [
        d.fold,
        d.date // 10000,
        (d.date // 100 % 100 - 1) // 3,
        d.sex,
        d.region,
        d.multi,
    ]
    if "event_year" in d:
        columns.append(d.event_year)
    return codes(*columns)


def sky_placebo(residual, trees, ordinary, sky, groups, perms):
    """每個可能的人口列與同層星曆列組合只推論一次，索引取回每次全排列的樹輸出。"""
    n = len(groups)
    count = np.bincount(groups)
    order = np.argsort(groups, kind="stable")
    offsets = count.cumsum() - count
    slot = np.empty(n, int)
    slot[order] = np.arange(n) - np.repeat(offsets, count)
    size = count[groups]
    start = size.cumsum() - size
    receiver = np.repeat(np.arange(n), size)
    donor = order[
        offsets[groups[receiver]] + np.arange(len(receiver)) - start[receiver]
    ]
    grid = np.empty(len(receiver), float)
    seen = np.zeros(n, int)
    for test, blob in trees:
        model = tree_from_string(blob)
        seen[test] += 1
        in_test = np.zeros(n, bool)
        in_test[test] = True
        use = np.flatnonzero(in_test[receiver])
        ensure(in_test[donor[use]].all(), "星曆置換跨折")
        for lo in range(0, len(use), 12000):
            ix = use[lo : lo + 12000]
            grid[ix] = tree_delta(model, ordinary[receiver[ix]], sky[donor[ix]])
    ensure(np.all(seen == 1), "星曆推論未覆蓋全部樣本")
    actual = residual @ grid[start + slot]
    null = np.empty(len(perms))
    for lo in range(0, len(perms), 64):
        ix = perms[lo : lo + 64]
        ensure(np.all(groups[ix] == groups), "星曆置換跨層")
        null[lo : lo + len(ix)] = grid[start + slot[ix]] @ residual
    return pvalue(null, actual), actual, np.quantile(null, QUANTILES)


def swap_test(advantage, draws=B):
    """同人兩盤獨立交換，統計量是原盤相對移日盤的總增量，正值有利原盤。"""
    x = np.asarray(advantage, float)
    rng = np.random.default_rng(SEED)
    actual = x.sum(axis=0)
    null = np.empty((draws, x.shape[1]))
    for lo in range(0, draws, 64):
        dest = null[lo : lo + 64]
        swaps = rng.integers(2, size=(len(dest), len(x)))
        dest[:] = actual - 2.0 * (swaps.astype(float) @ x)
    return pvalue(null, actual), actual, np.quantile(null, QUANTILES, axis=0)


def contrast(pred, key, pairs, base):
    if key in pairs:
        a, b = pairs[key]
        return prob(pred[a]), prob(pred[b])
    return prob(pred[key]), base


def contributions(pred, links, pairs, base, y):
    score, gain = [], []
    for key in links:
        prob1, ref = contrast(pred, key, pairs, base)
        score.append(logit(prob1) - (0 if key.startswith("R1-") else logit(ref)))
        gain.append((ref - y) ** 2 - (prob1 - y) ** 2)
    return np.column_stack(score), np.column_stack(gain)


def evaluate(t, keep, pred, control, units, null, attrs, trees):
    d = t.frame.iloc[keep]
    ensure(d.uid.is_unique and len(d) > 0, "人員重複或沒有觀測")
    labels = d.y.to_numpy(float)
    blocks = d.block.to_numpy()
    base = prob(pred["T0"])
    ensure(np.array_equal(base, control["T0"]), "負控制不可重估基準")
    residual = labels - base
    spec = registered()[t.name]
    pairs = spec["pairs"]
    links = [*spec["predictions"], *pairs]
    ensure(set(pred) == set(control) == {"T0", *spec["predictions"]}, "對照名冊不符")
    active = mask(t.name, "standard")
    ids = [r.rule_id for r, ok in zip(book().rules, active, strict=True) if ok]
    ensure(
        len(set(ids)) == len(ids)
        and set(ids) == {r for a in spec["units"].values() for r in a},
        "逐欄名冊不符",
    )
    ensure(units.shape == null.shape == (len(d), len(active)), "單項形狀不符")
    g = strata(d)
    sizes = np.bincount(g)
    perms = np.empty((B, len(d)), dtype=np.int32)
    for j, ix in enumerate(permutations(g, B, SEED)):
        perms[j] = ix
    movable = int(sizes[sizes > 1].sum())
    print(t.name, "兩種置換", B, "可移動", movable, "總列", len(d), flush=True)
    main, gain = contributions(pred, links, pairs, base, labels)
    alt, alt_gain = contributions(control, links, pairs, base, labels)
    values = np.column_stack([main, units[:, active]])
    pp, actual, ci = score_placebo(residual, values, perms)
    j = links.index("R3-sky")
    pp[j], actual[j], ci[:, j] = sky_placebo(
        residual, trees, t.ordinary[keep], t.real.sky[keep], g, perms
    )
    del perms
    shift_delta = values - np.column_stack([alt, null[:, active]])
    shift_delta *= residual[:, None]
    p2, z2, ci2 = swap_test(np.column_stack([shift_delta, gain - alt_gain]))
    del shift_delta
    ncolumns = values.shape[1]
    info = binary_pairs(labels, pred, blocks, pairs)
    corr_keys = ["T0", *VOTERS, "R2-nested", "R2-KO", "R4-Stack"]
    report = dict(
        source=t.name,
        n=len(d),
        baseline=metrics(labels, base, base, calibration=True),
        models={},
        rules={},
        permutations=B,
        groups=len(sizes),
        movable=movable,
        first=int(d.block.min()),
        last=int(d.block.max()),
        consensus=curve(labels, pred["R4-Stack"], base, attrs, d.fold.to_numpy()),
        correlations=dict(
            names=corr_keys,
            **association(np.column_stack([pred[k] for k in corr_keys]), labels, base),
        )
        if len(d) > 1
        else None,
        prediction_sha256=commitment(pred, control, units, null, attrs),
    )
    source = t.real.design
    freq = np.bincount(source.rows[keep], minlength=len(source.x))
    coverage = freq @ (np.abs(source.x[:, active]) > 1e-7)
    for i, key in enumerate(links + ids):
        model = i < len(links)
        p, ref = (
            contrast(pred, key, pairs, base)
            if model
            else (offset(base, values[:, i]), base)
        )
        combined = max(pp[i], p2[i], p2[i + ncolumns] if model else 0.0)
        row = comparison(labels, p, ref, blocks, (combined, actual[i], ci[:, i]))
        row.update(cohort_p=pp[i], shift_p=p2[i], shift_score=z2[i], shift95=ci2[:, i])
        if model:
            donor, donor_ref = contrast(control, key, pairs, base)
            row.update(
                shift_brier_p=p2[i + ncolumns],
                shift_brier_sum=z2[i + ncolumns],
                shift_brier95=ci2[:, i + ncolumns],
                shift_brier=float(costs(labels, donor)[1].mean()),
                shift_ref_brier=float(costs(labels, donor_ref)[1].mean()),
                **info[key],
            )
            report["models"][key] = row
        else:
            row["coverage_n"] = int(coverage[i - len(links)])
            report["rules"][key] = row
    return report
