"""在事先登記的發現資料分區產生折外預測，模型另存純資料。"""

import hashlib
import json

import numpy as np
import pandas as pd

from ..data.common import store
from ..data.splits import NATAL, RESTRICT, ROOT, encode
from ..ledger import read_events
from ..vault import check_seal
from .controls import with_offsets
from .evaluation import evaluate
from .models import json_safe
from .study import crossfit, final_train, natal_study


def dump(obj):
    return (
        json.dumps(
            json_safe(obj),
            ensure_ascii=False,
            allow_nan=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        + "\n"
    ).encode()


def save(path, obj):
    store(path, dump(obj))


def oof_path(name):
    return (RESTRICT if name == "cura" else ROOT / "data") / "oof" / f"{name}.parquet"


def load_oof(name, frame):
    table = pd.read_parquet(oof_path(name))
    kept = frame[frame.fold >= 0].reset_index(drop=True)
    if not kept.fold.equals(table.fold) or not np.allclose(
        table.T0, kept.p0, atol=1e-12, rtol=0
    ):
        raise ValueError("折外輸出與普通基準未對位")
    return table.drop(columns=["fold"])


def guard(stage, name, plan):
    state = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    natal = stage == "natal"
    if (
        not state["vault_sealed"]
        or state["stage"] != ("Stage 2" if natal else "Stage 3")
        or (ROOT / f"configs/{stage}_oot_freeze.json").exists()
    ):
        raise PermissionError("不得在此階段調整模型")
    check_seal(ROOT)
    ledger = read_events(ROOT / "experiments/forking_paths_ledger.jsonl")
    prefix = ("G2A" if natal else "G2B") + "-M-" + name + "-"
    indexed = {r["exp_id"]: r["event"] for r in ledger}
    if any(indexed.get(prefix + k) != "register" for k in plan["trials"]):
        raise PermissionError("未事前登記或已結案")


def load_study(name):
    if name in NATAL:
        return natal_study(name, with_offsets(name), discovery=True)
    from ..dynamic.matrix import dynamic_study

    return dynamic_study(name, with_offsets(name), discovery=True)


def execute(name):
    stage = "natal" if name in NATAL else "dynamic"
    plan = json.loads((ROOT / f"configs/{stage}_trials.json").read_bytes())[name]
    guard(stage, name, plan)
    report = ROOT / f"reports/{stage}"
    model_file = ROOT / f"models/{stage}/{name}.json"
    final = report / f"{name}_oof.json"
    if final.exists():
        raise FileExistsError("此發現區分析已完成")
    print("裝載", name, flush=True)
    task = load_study(name)
    oof, single, folds, trees, selected = crossfit(task, progress=True)
    print(name, "依預案重擬發現全窗", flush=True)
    model = final_train(task)
    save(model_file, model)
    df = pd.DataFrame(oof)
    df["fold"] = task.frame.fold.to_numpy()[selected]
    blob = encode(df)
    if len(blob) >= 10_000_000:
        raise ValueError("逐列輸出超出版本大小上限")
    store(oof_path(name), blob)
    load_oof(name, task.frame)
    details = []
    for item in folds:
        k = item.pop("knockoff")
        item.update(
            ko_selected=int(k["selected"].sum()),
            ko_equivalent=int(k["equivalent"].sum()),
            minimum_q=float(k["q"].min()),
            ko_gap=k["gap"],
        )
        item.pop("single")
        details.append(item)
    save(
        report / f"{name}_inner.json",
        dict(
            folds=details,
            choice=model["choice"],
            model_sha256=hashlib.sha256(model_file.read_bytes()).hexdigest(),
            oof_sha256=hashlib.sha256(blob).hexdigest(),
        ),
    )
    result = evaluate(task, selected, oof, single, trees, progress=True)
    save(final, result)
    print(name, "完成", len(result["models"]), len(result["rules"]), flush=True)
