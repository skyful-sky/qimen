"""可在凍結前後進行的折外完整性檢查。只重算既有預測的統計量，不擬合。"""

import argparse

import numpy as np

from qimen_lab.data.splits import ROOT, folds
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.custody import STAGES, read_json
from qimen_lab.research.execution import load_oof, oof_path, save
from qimen_lab.research.sparse import PLAN
from qimen_lab.research.statistics import metrics
from qimen_lab.vault import ensure, sha256


def run(stage, name):
    folder = ROOT / f"reports/{stage}"
    weights = ROOT / f"models/{stage}/{name}.json"
    model = read_json(weights)
    trained = read_json(folder / f"{name}_inner.json")
    report = read_json(folder / f"{name}_oof.json")
    ensure(
        sha256(weights) == trained["model_sha256"]
        and sha256(oof_path(name)) == trained["oof_sha256"],
        "摘要錯誤",
    )
    d = with_offsets(name)
    oof = load_oof(name, d)
    held = d[d.fold >= 0]
    check = []
    for route in oof:
        r = report["baseline"] if route == "T0" else report["models"][route]
        m = metrics(held.y, oof[route], oof.T0)
        for k in m:
            if m[k] is not None:
                check.append(abs(r[k] - m[k]))
    ensure(max(check) < 1e-11, "指標重算未通過")
    windows = []
    iterations = []
    gaps = []

    def validate(f, x):
        ensure(f["n"] == len(x) and f["last_block"] == x.block.max(), "訓練窗不符")
        for v in f["sparse"].values():
            ensure(
                len(set(v["at"])) == len(v["values"])
                and v["steps"] <= PLAN["r2"]["iterations"],
                "權重或求解次數不符",
            )
            gaps.append(v["gap"])
            iterations.append(v["steps"])
        for choice, stat in f["inner"].items():
            windows = stat["folds"]
            ensure(
                [n for n, ll, b in windows]
                == [len(test) for _, test in folds(x, inner=True)],
                "內窗分母不符",
            )
            ensure(
                np.isclose(sum(b for n, ll, b in windows) / stat["n"], stat["brier"]),
                "內窗加權不符",
            )
        ensure(
            f["choice"]
            == min(
                f["inner"], key=lambda k: (f["inner"][k]["brier"], f["inner"][k]["ll"])
            )
            or f["inner"][f["choice"]]["brier"]
            == min(t["brier"] for t in f["inner"].values()),
            "選項非依內窗",
        )

    for (tr, te), f in zip(folds(d), trained["folds"], strict=True):
        x, y = d.iloc[tr], d.iloc[te]
        validate(f, x)
        ensure(
            set(x.uid).isdisjoint(y.uid) and x.block.max() < y.block.min(), "同人跨窗"
        )
        if "parent" in d:
            ensure(
                set(x.parent).isdisjoint(y.parent) and x.settled.max() < y.ts.min(),
                "市場資訊集不符",
            )
        windows.append([len(x), len(y), int(x.block.max()), int(y.block.min())])
    from qimen_lab.research.availability import known_at_close

    validate(model, d.iloc[known_at_close(d)])
    if name == "market":
        ensure(
            model["availability"]["last_settled"] < d.ts.max(), "整窗重擬含未結算結果"
        )
    k = model["knockoff"]
    ensure(
        set(model["sparse"]["R2-KO"]["at"]) <= set(np.flatnonzero(k["selected"])),
        "非入選項留存",
    )
    ensure(
        np.all(np.asarray(k["q"])[k["selected"]] <= PLAN["knockoff"]["q"]),
        "替身 q 超界",
    )
    return dict(
        windows=windows,
        n=len(held),
        metrics_recomputed=len(check),
        max_error=max(check),
        solves=len(gaps),
        steps=max(iterations),
        max_gap=max(gaps),
        above_tolerance=sum(g > PLAN["r2"]["tol"] for g in gaps),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=STAGES)
    args = p.parse_args()
    details = {n: run(args.stage, n) for n in STAGES[args.stage][1]}
    save(ROOT / f"reports/{args.stage}/fit_checks.json", details)
    for k, r in details.items():
        print(k, r["n"], r["max_error"], r["above_tolerance"])
