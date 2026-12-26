"""預先登記的模型與逐欄名冊。統計分母獨立於資料支撐與成績。"""

from __future__ import annotations

import json
from functools import cache

import numpy as np

from ..data.common import ROOT
from ..natal.domain_rules import FLOW, SCHOOLS, TARGETS, book, domain
from ..vault import ensure
from .outcomes import STATIC, TASKS

PLAN = json.loads((ROOT / "configs/domain_learning.json").read_bytes())
LOCK = ROOT / "configs/domain_trials.json"
REPORT = ROOT / "reports/expansion"
MODELS = ROOT / "models/expansion"
FREEZE = ROOT / "configs/domains_oot_freeze.json"
LEDGER = ROOT / "experiments/forking_paths_ledger.jsonl"
VOTERS = ["R2-" + k for k in SCHOOLS] + ["R3-sky"]
STACK_INPUTS = VOTERS + ["R2-nested", "R2-KO"]


def design(name):
    ensure(name in TASKS, "任務不在名冊")
    c = book()
    fam = [f for f in c.count if name not in STATIC or f not in FLOW]
    candidates = [k for k in PLAN["candidates"] if k != "noFlow" or name not in STATIC]
    preds = ["R1-" + a for a in SCHOOLS] + ["R2-" + a for a in SCHOOLS]
    preds += ["R2-" + a for a in candidates] + [
        "R2-nested",
        "R2-KO",
        "R3-sky",
        "R4-Stack",
        "R4-Gated",
    ]
    pairs = {
        "H2H-classic": ["R1-Tianji", "R1-Feixing"],
        "H2H-adjusted": ["R2-Tianji", "R2-Feixing"],
        "INC-Power": ["R2-standard", "R2-noPower"],
        "INC-Palace": ["R2-standard", "R2-area"],
    }
    if name not in STATIC:
        pairs["INC-Flow"] = ["R2-standard", "R2-noFlow"]
    return dict(
        candidates=candidates,
        active=fam,
        predictions=preds,
        pairs=pairs,
        units={f: [v.rule_id for v in c.rules if v.family == f] for f in fam},
    )


def registry():
    return {n: design(n) for n in TASKS}


@cache
def registered():
    m = json.loads(LOCK.read_bytes())
    ensure(m == registry(), "登記清單不符")
    return m


def count(v):
    return len(v["predictions"]) + len(v["pairs"]) + sum(map(len, v["units"].values()))


def total():
    return sum(count(v) for v in registered().values())


def mask(name, tag):
    c = book()
    active = c.mask(*registered()[name]["active"])
    if tag in SCHOOLS:
        return active & c.mask(*SCHOOLS[tag])
    if tag == "standard":
        return active
    if tag == "noPower":
        # 保留強弱主項與一般十神、支合沖，刪去旺弱喜忌的乘積。
        keep = np.array(
            [
                not (
                    (r.family == "BA" and len(r.raw_key) > 1)
                    or (r.family in ("BY", "BL") and not r.raw_key.startswith("干"))
                )
                for r in c.rules
            ]
        )
    elif tag == "noAids":
        keep = ~c.mask("TP", "FP")
    elif tag == "noFlow":
        keep = ~c.mask(*FLOW)
    elif tag == "area":
        houses = TARGETS[domain(name)][1]
        keep = np.array(
            [r.system != "紫微斗數" or r.raw_key[:-1] in houses for r in c.rules]
        )
    else:
        raise ValueError("未登記方案")
    return active & keep


def entries():
    for name, cfg in registered().items():
        for tag in [
            "T0-Stat",
            "T0-Placebo",
            *cfg["predictions"],
            *cfg["pairs"],
            *("UNIT-" + v for v in cfg["units"]),
        ]:
            desc = tag + " 既定時間窗對照"
            if tag.startswith("UNIT-"):
                group = cfg["units"][tag[5:]]
                desc = f"{group[0]} 至 {group[-1]} 共 {len(group)} 項逐欄單步對照，全部單列校正"
            yield (
                f"G45-{name}-{tag}",
                "G45-Eval",
                name + " " + desc,
                "Zone 1 新領域四外三內及獨立時外",
                "register",
                {},
            )
