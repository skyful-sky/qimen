"""終期開放資料。先承諾預測摘要，才將保留標籤交予統計函式。"""

import hashlib

import numpy as np

from ..fusion import execution as fusion
from ..fusion.audit import curve
from ..fusion.protocol import dates
from ..research import confirmation as core
from ..research import evaluation
from ..research.baseline import categorical_metrics
from ..research.controls import strata
from ..research.execution import dump
from ..vault import ensure
from . import PLAN
from .inference import binary_pairs


def evaluate_open(name, d, commit, *, progress=False):
    """只呼叫已凍結推論。輸入 d 為原始分區，地震資料此時仍為每事件一列。"""
    model = core.model_of(name)
    data = core.targets(name, d)
    n = len(data)
    if name == "market":
        ensure(data.groupby("parent").block.nunique().max() == 1, "母事件拆分")
    task, first, units = core.forecast(name, data, model)
    more, attrs, extra = fusion.forecast_fused(task, first, unit=True)
    pred = {**first, **more}
    ensure(not (more.keys() & first.keys()) and "y" not in task.frame, "盲測輸入未隔離")
    role = core.occupation_transfer(task, model, pred) if name == "occupation" else {}
    # 同時承諾所有逐條分數、十類分布和強判旗標。只釋出雜湊。
    h = hashlib.sha256(core.forecast_bytes(pred))
    for a in (units, extra, attrs["call"], *role.values()):
        h.update(np.ascontiguousarray(a).tobytes())
    mark = dict(source=name, n=n, prediction_sha256=h.hexdigest(), sequence=list(pred))
    commit(mark)
    core.attach_labels(task, data)
    ix = np.arange(n)
    result = evaluation.evaluate(
        task, ix, first, units, [(ix, model["tree"])], progress=progress
    )
    frame = task.frame
    ids = [r["rule_id"] for r in fusion.rules().get(name, {}).get("rules", [])]
    mix = fusion.evaluate(
        frame,
        {"T0": pred["T0"], **more},
        extra,
        strata(frame, name),
        ids,
        dates(name, frame),
        terminal=True,
    )
    for key in ("models", "rules"):
        ensure(not (mix[key].keys() & result[key].keys()), "重複識別碼")
        result[key].update(mix[key])
    y = frame.y.to_numpy(float)
    pairs = binary_pairs(y, pred, frame.block.to_numpy(), evaluation.comparisons(task))
    ensure(result["models"].keys() == pairs.keys(), "成對比較有缺項")
    for k, v in pairs.items():
        result["models"][k].update(v)
    result.update(
        prediction_sha256=mark["prediction_sha256"],
        periods=mix["periods"],
        selective=curve(
            y,
            more.get("R4-Augmented", more["R4-Stack"]),
            pred["T0"],
            attrs,
            frame.fold.to_numpy(),
        ),
    )
    if role:
        result["transfer"] = {
            k: categorical_metrics(data.role.to_numpy(), a) for k, a in role.items()
        }
    spec = PLAN["sources"][name]
    ensure(
        set(result["models"]) == set(spec["models"])
        and len(result["rules"]) == spec["rules"],
        "終期預登記不符",
    )
    ensure(len(dump(result)) < 9_600_000, "摘要超額")
    return result
