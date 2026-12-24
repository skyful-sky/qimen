"""各來源用發現段的已知輸入演練正式推論，不看時外資料。"""

import numpy as np
import pandas as pd

from qimen_lab.data.splits import DYNAMIC, ROOT
from qimen_lab.dynamic.matrix import blind_frame, features_path
from qimen_lab.research.confirmation import forecast, model_of
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.execution import save
from qimen_lab.vault import ensure


def check(name):
    d = with_offsets(name)
    ix = np.linspace(0, len(d) - 1, 21, dtype=int)
    full = pd.read_parquet(features_path(name))
    model = model_of(name)
    x = blind_frame(name, d.iloc[ix])
    t, p, units = forecast(name, x, model)
    a = full.iloc[ix].to_numpy()
    ensure(
        list(full) == model["features"] and np.array_equal(t.designs["standard"].x, a),
        "匿名重算未對位",
    )
    ensure(
        all(np.isfinite(v).all() and len(v) == len(ix) for v in p.values()),
        "無標籤推論有缺漏",
    )
    for kind, obs in t.extras["telemetry"].items():
        for route, base in [("T0", "T0"), ("R2", "R2-standard")]:
            miss = ~obs.available
            ensure(
                np.array_equal(p[f"ENV-{kind}-{route}"][miss], p[base][miss]),
                "缺量測後備錯誤",
            )
    return dict(
        n=len(ix), models=len(p), shapes=units.shape[1], matched=len(a), inputs=list(x)
    )


if __name__ == "__main__":
    report = {name: check(name) for name in DYNAMIC}
    save(ROOT / "reports/dynamic/forecast_checks.json", report)
    print(report)
