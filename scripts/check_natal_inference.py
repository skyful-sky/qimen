"""用發現區的輸入演練一次性評分流程。沒有結果欄、沒有重新擬合。"""

import numpy as np

from qimen_lab.data.common import ROOT
from qimen_lab.data.splits import NATAL, load
from qimen_lab.natal.matrix import discovery_grid
from qimen_lab.natal.moments import is_leap
from qimen_lab.research.confirmation import forecast, model_of, occupation_transfer
from qimen_lab.research.execution import save
from qimen_lab.research.study import predict
from qimen_lab.vault import ensure


def check(name):
    model = model_of(name)
    full = load(name).drop(columns=["uid", "y", "role"], errors="ignore")
    idx = [
        0,
        len(full) // 2,
        len(full) - 1,
        next(i for i, d in enumerate(full.date) if is_leap(int(d))),
    ]
    if name == "cura":
        idx.append(
            next(
                i
                for i, r in enumerate(full.itertuples())
                if int((r.ts + r.offset * 60) % 86400) // 3600 == 23
            )
        )
    d = full.iloc[idx].copy()
    task, p, units = forecast(name, d, model)
    ensure("uid" not in task.frame and "y" not in task.frame, "未完全盲化")
    errors = []
    for k, variant in task.designs.items():
        discover = discovery_grid(name, full, k)
        observed = variant.x[variant.rows]
        reference = discover.mean()[discover.rows[idx]]
        errors.append(float(np.max(np.abs(observed - reference))))
    ensure(max(errors) < 1e-7, "盤面未完全重現")
    rev = np.arange(len(d))[::-1]
    q, _ = predict(task, model, rev)
    ensure(
        all(np.allclose(p[k][rev], v, atol=1e-12) for k, v in q.items()),
        "預測依賴批次順序",
    )
    if name == "occupation":
        ensure(
            all(
                np.allclose(v.sum(axis=1), 1.0)
                for v in occupation_transfer(task, model, p).values()
            ),
            "職業機率未守恆",
        )
    return {
        "rows": len(d),
        "models": len(p),
        "variants": len(errors),
        "maximum_difference": max(errors),
        "shapes": units.shape[1],
    }


if __name__ == "__main__":
    out = {}
    for name in NATAL:
        out[name] = check(name)
        print(name, out[name], flush=True)
    save(ROOT / "reports/natal/forecast_checks.json", out)
