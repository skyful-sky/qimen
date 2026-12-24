"""時外確認。統計基準、規則、候選設定及學習權重均由訓練區凍結，不作擬合。"""

import hashlib
import json

import numpy as np
import pandas as pd

from ..data.splits import NATAL, ROOT, encode
from ..natal.matrix import generate
from ..natal.moments import births, is_leap
from ..vault import ensure, write_once
from .custody import read_json
from .evaluation import evaluate
from .execution import dump
from .models import baseline_predict, update_categories
from .sparse import Design
from .study import natal_study, predict

NATAL_FIELDS = (
    "date",
    "sex",
    "age",
    "region",
    "multi",
    "ts",
    "lat",
    "lon",
    "offset",
    "event_year",
    "block",
    "fold",
)


def model_of(name):
    folder = "natal" if name in NATAL else "dynamic"
    return read_json(ROOT / f"models/{folder}/{name}.json")


def held_natal(name, d):
    """非閏月直接沿用逐盤相同的標準值。只對真閏月另排。"""
    modes = (
        ("standard", "boundary", "apparent", "zi") if name == "cura" else ("standard",)
    )
    task = natal_study(name, d, modes=modes)
    seq = list(births(d))
    take = np.array([is_leap(b.day) for b in seq])
    v = task.designs["standard"]
    x = v.x[v.rows].copy()
    if take.any():
        changed = generate([seq[i] for i in np.flatnonzero(take)], "leap", save=False)
        x[take] = changed.mean()[changed.rows]
    task.designs["leap"] = Design.plain(x)
    return task


def blind_study(name, d, model):
    if name in NATAL:
        x = d[[col for col in NATAL_FIELDS if col in d]].copy()
        x["p0"] = baseline_predict(model["baseline"], x)
        t = held_natal(name, x)
    else:
        from ..dynamic.matrix import blind_frame, dynamic_study

        x = blind_frame(name, d)
        x["p0"] = baseline_predict(model["baseline"], x)
        t = dynamic_study(name, x, discovery=False)
    ensure(
        not {"y", "role", "answer", "ref", "magnitude"}.intersection(t.frame.columns),
        "盲推論含目標欄位",
    )
    ensure([r.rule_id for r in t.book.rules] == model["features"], "條件表次序異動")
    return t


def targets(name, d):
    if name == "quake":
        from ..data.dynamic import paired

        return paired(d)
    return d


def forecast(name, d, model, *, unit=True):
    t = blind_study(name, d, model)
    idx = np.arange(len(t.frame))
    out, units = predict(t, model, idx, unit=unit)
    return t, out, units


def forecast_bytes(out):
    return encode(pd.DataFrame(out))


def attach_labels(task, frame):
    ensure(len(task.frame) == len(frame) and "y" not in task.frame, "盲推論對位失敗")
    if "ts" in frame:
        ensure(np.array_equal(task.frame.ts, frame.ts), "時刻未對位")
    task.frame = task.frame.assign(y=frame.y.to_numpy())


def occupation_transfer(task, model, pred):
    prior = baseline_predict(model["categories"], task.frame)
    return {k: update_categories(prior, v) for k, v in pred.items()}


def confirm(name, arm):
    stage = arm.stage
    model = model_of(name)
    d = targets(name, arm.read_once(name))
    ensure(model["last_block"] < d.block.min(), "確認與訓練期重疊")
    print(name, "開放區盲推論", flush=True)
    t, p, units = forecast(name, d, model)
    pred = forecast_bytes(p)
    sha = hashlib.sha256(pred).hexdigest()
    # 一次寫下預測摘要後才交給評分器。沒有供再次選模的逐人保留檔。
    write_once(
        ROOT / f"state/oot_{stage}_{name}_pred.json",
        {
            "source": name,
            "n": len(d),
            "prediction_sha256": sha,
            "freeze_sha256": arm.digest,
        },
    )
    attach_labels(t, d)
    idx = np.arange(len(t.frame))
    results = evaluate(t, idx, p, units, [(idx, model["tree"])], progress=True)
    results["prediction_sha256"] = sha
    results["freeze_sha256"] = arm.digest
    if name == "occupation":
        from .baseline import categorical_metrics

        proles = occupation_transfer(t, model, p)
        results["transfer"] = {
            k: categorical_metrics(d.role.to_numpy(), a) for k, a in proles.items()
        }
    folder = ROOT / f"reports/{stage}"
    out = folder / f"{name}_oot.json"
    write_once(out, json.loads(dump(results)))
    print(name, "已寫入時外摘要", flush=True)
    return results
