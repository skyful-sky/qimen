"""時間移位與隔離外應負控制。代價函數採每列原始的普通機率。"""

import numpy as np
from scipy.special import logit

from ..research.controls import codes, permutations
from ..research.evaluation import comparison, pvalue, score_placebo
from ..research.sparse import PLAN
from ..research.statistics import metrics, offset, prob


def shift(y, base, p, pi, ts):
    """標準盤只依時刻，地震交換嚴格限同地點同分秒的病例與參照。"""
    delta = logit(prob(p)) - logit(base)
    denom = np.square(y - base).sum()
    b0 = np.where(y == 1, np.log(base), np.log1p(-base)).mean()
    obs = metrics(y, p, base)
    null = np.empty((len(pi), 2))
    moved = 0
    for i in range(0, len(pi), 40):
        ix = pi[i : i + 40]
        moved += int(np.sum(ts[ix] != ts))
        placebo = offset(base, delta[ix])
        null[i : i + len(ix), 0] = 1 - np.square(y - placebo).sum(axis=1) / denom
        null[i : i + len(ix), 1] = (
            np.where(y == 1, np.log(placebo), np.log1p(-placebo)).mean(axis=1) - b0
        )
    return dict(
        permutations=len(pi),
        moved_share=moved / pi.size,
        bss=obs["bss"],
        delta_ll=obs["delta_ll"],
        perm_bss=float(pvalue(null[:, 0], obs["bss"])),
        perm_ll=float(pvalue(null[:, 1], obs["delta_ll"])),
        null_bss=np.quantile(null[:, 0], [0.025, 0.5, 0.975]),
        null_delta_ll=np.quantile(null[:, 1], [0.025, 0.5, 0.975]),
    )


def audit(task, idx, pred, report, groups, perms):
    d = task.frame.iloc[idx]
    y = d.y.to_numpy(float)
    base = prob(pred["T0"])
    b = report["models"]["R2-standard"]
    result = shift(y, base, pred["R2-standard"], perms, d.ts.to_numpy())
    report["shift"] = result
    b["score_perm_p"] = b["perm_p"]
    b["perm_p"] = max(b["perm_p"], result["perm_bss"], result["perm_ll"])
    report["exposure"] = {}
    for kind, obs in task.extras["telemetry"].items():
        valid = obs.available[idx]
        z = obs.design.x[idx]
        if not valid.any():
            raise ValueError("沒有已登記的環境資料")
        # 保持缺測位置，僅交換同群中有量測者的附加項。
        strata = codes(groups, valid)
        pi = np.stack(list(permutations(strata, len(perms), PLAN["seed"]))).astype(
            np.int32
        )
        item = dict(
            n=int(valid.sum()),
            fraction=float(valid.mean()),
            nonzero=(z[valid] != 0).sum(axis=0),
            observed={},
        )
        for tag, ref, key in (
            (f"ENV-{kind}-T0", "T0", f"ENV-{kind}-T0"),
            (f"ENV-{kind}-R2", "R2-standard", f"INC-{kind}"),
        ):
            p, q = prob(pred[tag]), prob(pred[ref])
            if not np.array_equal(p[~valid], q[~valid]):
                raise ValueError("缺量測未退回參照")
            increment = logit(p) - logit(q)
            pp, s, ci = score_placebo(y - q, increment[:, None], pi)
            entry = comparison(y, p, q, d.block.to_numpy(), (pp[0], s[0], ci[:, 0]))
            report["models"][key] = entry
            item["observed"][key] = metrics(y[valid], p[valid], q[valid])
        report["exposure"][kind] = item
        del pi
    if task.name == "quake":
        # 配對鍵只交評分層。輸出條件勝率，不作無條件事件率。
        u = d.uid.to_numpy()
        a, b = (np.flatnonzero(y == v) for v in (1, 0))
        if not np.array_equal(u[a], u[b]):
            raise ValueError("配對錯位")
        report["paired"] = {}
        for tag, p in pred.items():
            diff = p[a] - p[b]
            report["paired"][tag] = dict(
                n=len(a),
                concordance=float(np.mean((diff > 0) + 0.5 * (diff == 0))),
                ties=int((diff == 0).sum()),
            )
