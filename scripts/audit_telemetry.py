"""只量測外應覆蓋，不讀取任何結果欄。"""

import json
import math

import numpy as np

from qimen_lab.data.splits import DYNAMIC, ROOT
from qimen_lab.dynamic.matrix import blind_frame
from qimen_lab.dynamic.telemetry import LOCK, measurements
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.execution import save


def separation(a, b):
    p, q, x, y = map(math.radians, [*a, *b])
    s = (
        math.sin((p - x) / 2) ** 2
        + math.cos(p) * math.cos(x) * math.sin((q - y) / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(s))


def coverage():
    cfg = json.loads(LOCK.read_bytes())
    env = cfg["weather"]
    distances = [
        separation(a, row["grid"]) for row in env["locations"] for a in row["grounds"]
    ]
    out = dict(
        grounds=len(distances),
        cells=len(env["locations"]),
        hours=env["hours"],
        periods=cfg["kp"]["periods"],
        distance_km_quantiles=np.quantile(distances, [0, 0.5, 0.9, 1]),
        sources={},
    )
    for name in DYNAMIC:
        d = blind_frame(name, with_offsets(name))
        obs = measurements(name, d)
        out["sources"][name] = dict(
            n=len(d), matched={k: int(v.available.sum()) for k, v in obs.items()}
        )
    return out


if __name__ == "__main__":
    results = coverage()
    print(results)
    save(ROOT / "reports/dynamic/telemetry_audit.json", results)
