"""在凍結統計函式返回時，只彙總既有損失、命中和條件方向。

不讀題目、命例、答案檔或終期面板。只監測三個已完成計算的函式，
不修改函式、局部變數、運算結果或隨機種子。不輸出逐題或逐人資料。
"""

from __future__ import annotations

import sys
from contextlib import contextmanager

import numpy as np

from qimen_lab.expansion.evaluation import evaluate as life_evaluation
from qimen_lab.expansion.matrix import polarity
from qimen_lab.expansion.protocol import SCHOOLS, mask
from qimen_lab.fusion.audit import specificity, support
from qimen_lab.research.evaluation import pvalue
from qimen_lab.terminal import PLAN
from qimen_lab.terminal.contest_eval import calibration, panel, placebo
from qimen_lab.terminal.inference import Resample, exact
from qimen_lab.terminal.open_eval import evaluate_open
from qimen_lab.vault import ensure

CODES = (placebo.__code__, evaluate_open.__code__, life_evaluation.__code__)
ROUTES = PLAN["models"]


def describe(hit, confidence, ll, bs):
    return {
        "raw": int(hit.sum()),
        "accuracy": float(hit.mean()),
        "logloss": float(ll.mean()),
        "brier": float(bs.mean()),
        "ece": calibration(confidence, hit),
    }


def subgroup(take, groups, ref, series, draws):
    """已完成計算的損失矩陣按題目切列。沿用同人同次位移，絕不重抽命盤。"""
    n = int(take.sum())
    result = {"n": n, "subjects": len(np.unique(groups[take]))}
    if n < 2:
        return result
    boot = Resample(groups[take])
    pick = draws[:, take]
    ll0, bs0, hit0, conf0 = (a[take] for a in ref)
    result["baseline"] = describe(hit0, conf0, ll0, bs0)
    result["models"] = {}
    for label, (ll, bs, hit, conf, changed) in series.items():
        h = hit[take]
        a, b = ll[take], bs[take]
        raw = describe(h, conf[take], a[:, 0], b[:, 0])
        raw.update(
            changed=int(changed[take].sum()),
            bss=1.0 - b[:, 0].sum() / bs0.sum(),
            delta_ll=(ll0 - a[:, 0]).mean(),
            bootstrap=boot.paired((a[:, 0], b[:, 0]), (ll0, bs0), h, hit0),
            mcnemar=exact(h, hit0),
        )
        if not label.startswith("T0-"):
            j = np.arange(n)
            dx = 1 - b[j, pick].sum(axis=1) / bs0.sum()
            dy = ll0.mean() - a[j, pick].mean(axis=1)
            raw.update(
                perm_bss=pvalue(dx, raw["bss"]),
                perm_ll=pvalue(dy, raw["delta_ll"]),
                null_bss=np.quantile(dx, [0.025, 0.5, 0.975]),
                null_delta_ll=np.quantile(dy, [0.025, 0.5, 0.975]),
            )
            raw["perm_p"] = max(raw["perm_bss"], raw["perm_ll"])
        result["models"][label] = raw
    return result


def directions(task, *, life):
    """沿用第 4 階段方向診斷，從已生成的標準矩陣逐欄檢查。"""
    design = task.real.design if life else task.designs["standard"]
    x = design.x[design.rows]
    if not life:
        return specificity(task.name, task.frame, x)
    weights = polarity(task.name)
    active = mask(task.name, "standard")
    groups = {k: weights[:, i] for i, k in enumerate(SCHOOLS)}
    groups["All"] = weights.sum(axis=1)
    y = task.frame.y.to_numpy()
    out = {}
    for school, w in groups.items():
        use = (w != 0) & active
        out[school] = support(x[:, use], w[use], y)
    return out


class Recorder:
    def __init__(self):
        self.panels = {}
        self.directions = {}
        self.errors = []
        self.buffer = {}

    def _point(self, values):
        """一個分區完成即清除匿名損失緩衝區。"""
        i = values["i"]
        key = values["key"]
        ensure(i == len(self.buffer) + 1 and key == ROUTES[i], "路線順序異動")
        self.buffer[key] = (
            *values["loss"],
            values["h"],
            values["p"][:, 0].max(axis=1),
            values["changed"],
        )
        if i != len(ROUTES) - 1:
            return
        k = PLAN["strata"][len(self.panels)]
        series, self.buffer = self.buffer, {}
        eligible = values["support"]
        by = {n: v[-1] for n, v in series.items() if not n.startswith("T0-")}
        union = np.logical_or.reduce(list(by.values()))
        ensure(not np.any(union & ~eligible), "未對應題發生機率異動")
        ref = (*values["ref"], values["hits"][0], values["base"][:, 0].max(axis=1))
        groups = values["boot"].index
        draw = values["pi"]
        ensure(len(draw) == PLAN["permutations"], "移日分母不符")
        self.panels[k] = {
            "mapped": subgroup(eligible, groups, ref, series, draw),
            "any_changed": subgroup(union, groups, ref, series, draw),
            "specific": {
                n: subgroup(v, groups, ref, {n: series[n]}, draw) for n, v in by.items()
            },
        }

    def _finished(self, code, _offset, _result):
        """稽核錯誤只記型別，不能中斷唯一一次正式計分。"""
        try:
            frame = sys._getframe(1)
            ensure(frame.f_code is code, "監測位置不符")
            if code is CODES[0]:
                caller = frame.f_back
                ensure(caller.f_code is panel.__code__, "不是完整分區")
                self._point(caller.f_locals)
            else:
                life = code is CODES[2]
                task = frame.f_locals["t" if life else "task"]
                ensure(task.name not in self.directions, "重複任務")
                self.directions[task.name] = directions(task, life=life)
        except Exception as exc:  # noqa: BLE001  附錄異常不得中斷唯一正式評估
            self.errors.append((code.co_name, type(exc).__name__))

    @contextmanager
    def observe(self):
        tool = 3
        mon = sys.monitoring
        mon.use_tool_id(tool, "終期衍生統計")
        try:
            mon.register_callback(tool, mon.events.PY_RETURN, self._finished)
            for code in CODES:
                mon.set_local_events(tool, code, mon.events.PY_RETURN)
            yield
        finally:
            for code in CODES:
                mon.set_local_events(tool, code, 0)
            mon.register_callback(tool, mon.events.PY_RETURN, None)
            mon.free_tool_id(tool)
            self.buffer.clear()
