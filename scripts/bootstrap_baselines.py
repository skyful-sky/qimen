"""從固定預測按整個時間群組重採樣。對數損失與平均平方誤差並由 sklearn 異源校驗。"""

from argparse import ArgumentParser
import json
import numpy as np
from sklearn.metrics import brier_score_loss, log_loss
from qimen_lab.research.controls import with_offsets
from qimen_lab.data.splits import ROOT, NAMES
from qimen_lab.research.statistics import costs, prob

OUT = ROOT / "reports/baselines"


def interval(name):
    d = with_offsets(name)
    x = d[d.fold >= 0]
    y = x.y.to_numpy()
    p = prob(x.p0)
    orig = json.loads((OUT / f"{name}.json").read_bytes())["T0-Stat"]
    if not (
        np.isclose(orig["logloss"], log_loss(y, p), atol=1e-12, rtol=0)
        and np.isclose(orig["brier"], brier_score_loss(y, p), atol=1e-12, rtol=0)
    ):
        raise ValueError("異源指標不一致")
    ll, bs = costs(y, p)
    g = np.unique(x.block, return_inverse=True)[1]
    count = np.bincount(g)
    n = len(count)
    # 十個箱內各自的總殘差。先按群組求和，再重抽，保持所有事件相關性。
    bin_number = np.floor(p * 10).astype(int)
    delta = np.bincount(g * 10 + bin_number, weights=p - y, minlength=n * 10).reshape(
        n, 10
    )
    if not np.isclose(
        np.abs(delta.sum(axis=0)).sum() / len(y), orig["ece"], atol=1e-12, rtol=0
    ):
        raise ValueError("校準值不一致")
    freq = np.random.default_rng(1072026).multinomial(n, np.full(n, 1 / n), size=2000)
    denom = freq @ count
    means = {
        "logloss": freq @ np.bincount(g, weights=ll) / denom,
        "brier": freq @ np.bincount(g, weights=bs) / denom,
        "ece": np.abs(freq @ delta).sum(axis=1) / denom,
    }
    return dict(
        blocks=n,
        replicates=len(freq),
        ci95={m: np.quantile(v, [0.025, 0.975]).tolist() for m, v in means.items()},
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("names", nargs="*", default=list(NAMES))
    names = parser.parse_args().names
    rows = {}
    for name in names:
        rows[name] = interval(name)
        print(name, rows[name]["blocks"], rows[name]["ci95"]["ece"], flush=True)
    if set(names) == set(NAMES):
        (OUT / "uncertainty.json").write_text(
            json.dumps(rows, indent=2, sort_keys=True) + "\n"
        )
