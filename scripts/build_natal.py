"""逐來源產生開放區命理特徵，並登錄覆蓋、去重及位元組摘要。"""

import argparse
import hashlib
import json
from time import perf_counter

import numpy as np

from qimen_lab.data.splits import NATAL, ROOT, load
from qimen_lab.natal.matrix import discovery_grid, table
from qimen_lab.natal.moments import BASE, MODES


def run(name):
    d = load(name)
    modes = MODES if name == "cura" else (BASE, "leap")
    report = {}
    for mode in modes:
        t = perf_counter()
        g = discovery_grid(name, d, mode, build=True)
        avg = g.mean()
        if mode == BASE:
            baseline = avg.copy()
        changed = np.any(avg != baseline, axis=1)[g.rows]
        evidence = hashlib.sha256()
        for item in (g.x, g.ptr, g.weight, g.rows):
            evidence.update(item.tobytes())
        report[mode] = {
            "people": len(d),
            "keys": len(g.ptr) - 1,
            "points": len(g.x),
            "active": int(np.any(g.x != 0, axis=0).sum()),
            "varying": int(np.sum(np.ptp(avg, axis=0) > 0)),
            "changed": int(changed.sum()),
            "sha256": evidence.hexdigest(),
        }
        if mode == BASE:
            counts = np.count_nonzero(avg, axis=0)
            report[mode]["nonzero_keys"] = {
                r.rule_id: int(n) for r, n in zip(table().rules, counts, strict=True)
            }
        print(
            name,
            mode,
            "盤",
            len(g.x),
            "變動",
            changed.sum(),
            "秒",
            round(perf_counter() - t, 1),
            flush=True,
        )
    out = ROOT / "reports/natal" / (name + "_features.json")
    out.parent.mkdir(exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("sources", nargs="+", choices=NATAL)
    for name in p.parse_args().sources:
        run(name)
