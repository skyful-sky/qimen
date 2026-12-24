"""只從發現集的盲欄重建標準盤。從未以結果或事件序號作矩陣特徵。"""

from functools import lru_cache

import numpy as np
import pandas as pd

from qimen_lab.data.splits import DYNAMIC, ROOT
from qimen_lab.dynamic.catalog import table
from qimen_lab.dynamic.clocks import clock
from qimen_lab.dynamic.matrix import blind_frame, features_path, inputs
from qimen_lab.dynamic.predicates import facts
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.execution import save
from qimen_lab.vault import ensure, sha256


def verify(name):
    d = blind_frame(name, with_offsets(name))
    p = features_path(name)
    saved = pd.read_parquet(p)
    c = table()
    ensure(
        list(saved) == [r.rule_id for r in c.rules] and len(saved) == len(d),
        "矩陣維度不符",
    )

    @lru_cache(maxsize=60000)
    def one(args):
        return c.vector(facts(clock(name, *args)))

    a = np.array([one(v) for v, loc, op in inputs(name, d)])
    ensure(np.array_equal(a, saved.to_numpy()), "判準重建不符")
    return dict(
        n=len(d),
        width=a.shape[1],
        sha256=sha256(p),
        nonconstant=int((np.ptp(a, axis=0) > 0).sum()),
        verified=len(d),
    )


if __name__ == "__main__":
    details = {n: verify(n) for n in DYNAMIC}
    print(details)
    save(ROOT / "reports/dynamic/table_checks.json", details)
