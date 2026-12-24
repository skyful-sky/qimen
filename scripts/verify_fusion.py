"""從已推送的流派預測、葉路徑與權重重現全部折外機率，絕不重擬或取用保留結果。"""

import numpy as np
import pandas as pd

from qimen_lab.data.splits import NAMES
from qimen_lab.fusion.execution import path, proposed
from qimen_lab.fusion.protocol import MODELS, REPORTS, design
from qimen_lab.fusion.stack import infer
from qimen_lab.fusion.summary import DEPLOY, adjusted, deployment
from qimen_lab.research.availability import known_at_close
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.custody import read_json
from qimen_lab.research.execution import load_oof, save
from qimen_lab.vault import ensure, sha256


def verify(name, r):
    model = MODELS / f"{name}.json"
    ensure(sha256(model) == r["model_sha256"], "融合權重變更")
    if name == "cura" and not path(name).exists():
        return dict(status="只有版本與摘要，未附受限原表")
    ensure(sha256(path(name)) == r["oof_sha256"], "融合機率變更")
    df = with_offsets(name)
    p = load_oof(name, df)
    prev = {k: p[k].to_numpy() for k in p if not k.startswith("ENV-")}
    meta = read_json(model)
    d = df[df.fold >= 0].reset_index(drop=True)
    x = design(name, df)[df.fold >= 0]
    mined, _ = proposed(name, x, prev["T0"], unit=False)
    prev.update(mined)
    saved = pd.read_parquet(path(name))
    ensure(
        d.fold.equals(saved.fold) and np.array_equal(prev["T0"], saved.T0),
        "折外矩陣順序不同",
    )
    diffs = []
    for m in meta["folds"]:
        train = d[d.fold < m["fold"]]
        te = d.fold == m["fold"]
        if len(train):
            ensure(train.block.max() < d[te].block.min(), "跨時點")
            if name == "market":
                train = train[
                    train.groupby("parent").settled.transform("max") < d[te].ts.min()
                ]
        ensure(len(train) == m["train"] and te.sum() == m["test"], "資訊截點不符")
        for mix in ("base", "mix"):
            beta = m["model"][mix]["beta"]
            ensure(
                min(beta) >= 0
                and sum(beta) <= 1 + 1e-9
                and m["model"][mix]["n"] == len(train),
                "堆疊限制不符",
            )
        inputs = {k: v[te] for k, v in prev.items()}
        result, attrs = infer(m["model"], inputs)
        for key, v in {**result, **attrs, **{k: inputs[k] for k in mined}}.items():
            diffs.append(
                np.max(abs(np.asarray(v, float) - saved.loc[te, key].to_numpy(float)))
            )
    ensure(meta["final"]["base"]["n"] == len(known_at_close(d)), "最終資訊可用性不符")
    ensure(max(diffs) < 1e-10, "重算結果不符")
    return dict(status="已驗證", n=len(d), max_error=max(diffs), checks=len(diffs))


if __name__ == "__main__":
    results = adjusted()
    ensure(read_json(DEPLOY) == deployment(results), "部署選擇不同")
    details = {}
    for name in NAMES:
        details[name] = verify(name, results[name])
        print(name, details[name], flush=True)
    dest = REPORTS / "checks.json"
    if not dest.exists():
        save(dest, details)
    else:
        expected = read_json(dest)
        for k, r in details.items():
            if "n" in r:
                ensure(r["n"] == expected[k]["n"], "公開分母異常")
