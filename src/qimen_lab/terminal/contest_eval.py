"""四分區評分。僅輸出群體摘要，不輸出個案題目、推論或正解。"""

from collections import Counter, defaultdict

import numpy as np

from ..contest import FULL, aggregate, chance, expected_trimmed
from ..research.evaluation import pvalue
from ..vault import ensure
from . import PLAN
from .inference import Resample, exact
from .transfer import S


def shifts(groups):
    """同一人在所有題目、模型及分區使用同一個位移。"""
    sid, ix = np.unique(groups, return_inverse=True)
    rng = np.random.default_rng(PLAN["seed"])
    return rng.integers(1, S, size=(PLAN["permutations"], len(sid)), dtype=np.int16)[
        :, ix
    ]


def costs(p, answer):
    chosen = p[np.arange(len(answer)), :, answer]
    return -np.log(chosen), np.sum(p * p, axis=-1) + 1 - 2 * chosen


def calibration(confidence, hit):
    bins = np.minimum((confidence * 10).astype(int), 9)
    return float(
        sum(abs((hit[bins == k] - confidence[bins == k]).sum()) for k in range(10))
        / len(hit)
    )


def editions(items, hits):
    """只公開完整題組或合併分區的屆分數。銀組單題不發布。"""
    by = defaultdict(list)
    for i, x in enumerate(items):
        if x.year is not None:
            by[x.year].append(i)
    out = {}
    for year, ix in sorted(by.items()):
        if len(ix) < 2:
            continue
        scores = hits[:, ix].sum(axis=1)
        groups = defaultdict(list)
        for i in ix:
            groups[items[i].group].append(i)
        complete = len(ix) == FULL[year]
        row = dict(
            n=len(ix),
            complete=complete,
            expected=sum(1 / items[i].k for i in ix),
            raw=scores.tolist(),
            trimmed=None,
            trim_expected=None,
        )
        if year >= 2018 and complete:
            ensure(sorted(map(len, groups.values())) == [5] * 8, "完整屆的組別分母不符")
            # 組編號本身不影響去首尾。跨兩位命主的同一出題組仍算一份。
            original = [indices for _, indices in sorted(groups.items())]
            row["trim_expected"] = expected_trimmed(
                [[items[i].k for i in g] for g in original]
            )
            row["trimmed"] = [
                aggregate(
                    year,
                    {j: (int(a[g].sum()), len(g)) for j, g in enumerate(original, 1)},
                ).trimmed
                for a in hits
            ]
        out[str(year)] = row
    return out


def by_master(items, hits):
    """按第九屆原出題師門彙總，題數不足兩題不發布分數。"""
    groups = defaultdict(list)
    for i, x in enumerate(items):
        if x.year == 2018 and x.method:
            groups[x.method].append(i)
    return {
        key: dict(
            n=len(ix),
            subjects=len({items[i].sid for i in ix}),
            raw=hits[:, ix].sum(axis=1).tolist() if len(ix) > 1 else None,
            random=chance([items[i].k for i in ix]),
        )
        for key, ix in groups.items()
    }


def placebo(loss, ref, draw):
    ll, b = loss
    ll0, b0 = ref
    j = np.arange(len(b))
    bss = 1 - b.sum(axis=0)[0] / b0.sum()
    gain = (ll0 - ll[:, 0]).mean()
    null_bss = 1 - b[j, draw].sum(axis=1) / b0.sum()
    null_ll = ll0.mean() - ll[j, draw].mean(axis=1)
    p1, p2 = map(float, (pvalue(null_bss, bss), pvalue(null_ll, gain)))
    return dict(
        perm_p=max(p1, p2),
        perm_bss=p1,
        perm_ll=p2,
        null_bss=np.quantile(null_bss, [0.025, 0.5, 0.975]),
        null_delta_ll=np.quantile(null_ll, [0.025, 0.5, 0.975]),
    )


def panel(fc, ids, answer, draw, *, pooled):
    items = [fc.items[i] for i in ids]
    boot = Resample([x.sid for x in items])
    y = answer[ids]
    hits = fc.first[:, ids] == y
    pi = draw[:, ids]
    base = fc.p[0, ids]
    ref = [a[:, 0] for a in costs(base, y)]
    support = np.array([fc.reasons[i] == "完整投影" for i in ids])
    coverage = dict(
        parsed=int(fc.parsed[ids].sum()),
        mapped=int(support.sum()),
        exact_and_mapped=int((fc.exact[ids] & support).sum()),
        subjects=boot.n,
        mapped_subjects=len({x.sid for x, v in zip(items, support, strict=True) if v}),
        reasons=dict(Counter(fc.reasons[i] for i in ids)),
    )
    result = dict(
        models={},
        rules={},
        coverage=coverage,
        random=chance([x.k for x in items]),
        choices=dict(Counter(x.k for x in items)),
        permutations=len(draw),
        bootstrap=PLAN["bootstrap"],
    )
    if pooled:
        result["by_year"] = editions(items, hits)
        result["school2018"] = by_master(items, hits)
    else:
        # 避免相減還原只有一題銀組的分數，分層逐屆表只列全屆。
        result["by_year"] = {
            k: v for k, v in editions(items, hits).items() if v["complete"]
        }
    for i, key in enumerate(PLAN["models"]):
        p = fc.p[i, ids]
        h = hits[i]
        loss = costs(p, y)
        ll, b = [a[:, 0] for a in loss]
        changed = np.max(abs(p[:, 0] - base[:, 0]), axis=1) > 1e-12
        row = dict(
            n=len(h),
            raw=int(h.sum()),
            accuracy=h.mean(),
            logloss=ll.mean(),
            brier=b.mean(),
            ece=calibration(p[:, 0].max(axis=-1), h),
            bss=1 - b.sum() / ref[1].sum(),
            delta_ll=(ref[0] - ll).mean(),
            changed=int(changed.sum()),
            choice_changed=int((fc.first[i, ids] != fc.first[0, ids]).sum()),
            bootstrap=boot.paired((ll, b), ref, h, hits[0]),
        )
        if not i:
            result["baseline"] = row
            continue
        row["mcnemar"] = exact(h, hits[0])
        row.update(boot.test(b, ref[1], not changed.any()))
        row.update(placebo(loss, ref, pi))
        if key.startswith("T0-"):
            row["perm_p"] = 1.0
        result["models"][key] = row
    result["coverage"]["any_changed"] = int(
        (np.max(abs(fc.p[3:, :, 0] - fc.p[0, :, 0]), axis=(0, 2))[ids] > 1e-12).sum()
    )
    result["coverage"]["any_choice_changed"] = int(
        np.any(fc.first[3:, ids] != fc.first[0, ids], axis=0).sum()
    )
    return result


def score(fc, labels):
    """在預測承諾後以 qid 對齊。既有樣本次序不被用作分數。"""
    keyed = {x["qid"]: x for x in labels}
    ensure(
        len(keyed) == len(labels) == len(fc.items)
        and set(keyed) == {x.qid for x in fc.items},
        "評分鍵不同",
    )
    ordered = [keyed[x.qid] for x in fc.items]
    answer = np.array([x["index"] for x in ordered])
    ensure(
        all(0 <= v < x.k for x, v in zip(fc.items, answer, strict=True)), "不存在的選項"
    )
    draw = shifts([x.sid for x in fc.items])
    masks = {
        k: np.array([x["stratum"] == k for x in ordered]) for k in ("gold", "silver")
    }
    masks["conservative_gold"] = np.array(
        [x["conservative_gold"] for x in ordered], bool
    )
    masks["pooled"] = np.ones(len(answer), bool)
    ensure(
        (masks["gold"] ^ masks["silver"]).all()
        and not np.any(masks["conservative_gold"] & masks["silver"]),
        "分區交集不符",
    )
    return {
        k: panel(fc, np.flatnonzero(masks[k]), answer, draw, pooled=k == "pooled")
        for k in PLAN["strata"]
    }
