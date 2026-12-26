"""整題條件事件映射，只接受遮罩後的 Atom 與另一路的生日資訊。"""

from __future__ import annotations

import json
from functools import cache

import numpy as np
import pandas as pd

from ..data.common import ROOT
from ..research.statistics import prob
from ..terminal import PLAN
from ..vault import ensure
from .execution import output, read
from .learning import predict, view
from .outcomes import CAL, DOB, TASKS, TIMED
from .partition import active

SPEC = json.loads((ROOT / "configs/domain_bridge.json").read_bytes())
LIFE = ["Life-" + k for k in SPEC["methods"]]
DEGREES = {"bachelor", "master_degree", "doctorate"}
STATIC = {"marriage": "spouse", "birth_child": "parent"}
CAUSE = {
    ("fatal_accident", "natural_death"): "accidental",
    ("acute_fatal", "cancer_fatal"): "acute_cause",
}


@cache
def available():
    return frozenset(active())


def term(task, year=0, sign=1):
    return ((task, year, 0), sign)


def age_ok(person, year, *, window=True):
    lo = year // 5 * 5 if window else year
    hi = lo + 4 if window else lo
    return CAL[0] <= lo <= hi < CAL[-1] and 15 <= person.age(lo) <= person.age(hi) <= 90


def timed(atoms, person):
    if any(
        a.polarity < 0 or not a.year_window or a.year_window[0] != a.year_window[1]
        for a in atoms
    ):
        return None
    years = [a.year_window[0] for a in atoms]
    domains = [a.domain for a in atoms]
    if len(set(years)) == 1 and len(atoms) == 2:
        for pair, task in CAUSE.items():
            if set(domains) == set(pair) and age_ok(person, years[0], window=False):
                return [
                    (term(task, years[0], 1 if key == pair[0] else -1),)
                    for key in domains
                ]
    if not set(domains) <= set(TIMED) or not all(age_ok(person, y) for y in years):
        return None
    if (
        len(set(domains)) == 1
        and len(set(years)) == len(years)
        and len({y // 5 for y in years}) == 1
    ):
        return [(term("when_" + domains[0], y),) for y in years]
    if len(set(years)) == 1 and len(set(domains)) == len(domains):
        return [(term("which_" + key, years[0]),) for key in domains]
    return None


def status(atoms):
    domains = [a.domain for a in atoms]
    if (
        len(atoms) == 2
        and len(set(domains)) == 1
        and domains[0] in STATIC
        and {a.polarity for a in atoms} == {-1, 1}
    ):
        return [(term(STATIC[a.domain], sign=a.polarity),) for a in atoms]
    if any(a.polarity < 0 for a in atoms) or len(set(domains)) != len(atoms):
        return None
    if set(domains) == {"divorce", "union_death"}:
        return [
            (term("divorced", sign=1 if key == "divorce" else -1),) for key in domains
        ]
    if set(domains) <= DEGREES:
        # P(學士)=1-P(碩博)。後二個類別先乘 P(碩博)，再乘條件機率。
        return [
            (term("degree_high", sign=-1),)
            if key == "bachelor"
            else (
                term("degree_high"),
                term("degree_doctor", sign=1 if key == "doctorate" else -1),
            )
            for key in domains
        ]
    return None


def mapping(parsed, person):
    if (
        person is None
        or not DOB[0] <= person.day.year < DOB[-1]
        or (person.day.month, person.day.day) == (1, 1)
        or not parsed.complete
        or parsed.semantic.blocked
        or parsed.narrow
    ):
        return None
    statements = parsed.semantic.statements
    if len(statements) < 2 or not all(len(a) == 1 for a in statements):
        return None
    atoms = [s[0] for s in statements]
    if any(a.age_window is not None or a.magnitude is not None for a in atoms):
        return None
    found = timed(atoms, person) if any(a.year_window for a in atoms) else status(atoms)
    if found and all(k in available() for opt in found for (k, _, _), _ in opt):
        return found
    return None


def life_cube(p):
    """日期第一格為原人先驗。新欄不存在的既有路線維持先驗。"""
    from ..terminal.transfer import M, S, translate

    ensure([k for k in PLAN["models"] if k.startswith("Life-")] == LIFE, "路線次序有誤")
    z = {key: prob(val).reshape(-1, S) for key, val in p.items()}
    base = z["T0"][:, :1]
    cube = np.broadcast_to(base, (M, len(base), S)).copy()
    for key in LIFE:
        label = key.removeprefix("Life-")
        if label not in z:
            ensure(label == "R2-noFlow", "未知的缺額")
            continue
        at = PLAN["models"].index(key)
        cube[at] = translate(base, z["T0"], z[label], label.startswith("R1-"))
        cube[at, :, 0] = z[label][:, 0]
    ensure(np.isfinite(cube).all() and np.all((cube > 0) & (cube < 1)), "新增機率越界")
    return cube


def estimate_life(cases, requested):
    """按來源批次推論。同一人、事件和年份不重算，既有職業與壽命分支留在原接口。"""
    from ..terminal.transfer import daily

    results = {}
    required = {t for t in requested if t[1] in TASKS}
    for name in sorted({n for _, n, _ in required}):
        ensure(name in available(), "沒有適用模型")
        keys = sorted((sid, year) for sid, k, year in required if k == name)
        rows = [
            r
            for sid, year in keys
            for r in daily(cases[sid], year, cases[sid].age(year) if year else 0)
        ]
        data = pd.DataFrame(rows)
        # 不傳入任何人物 ID、題面、結果或事後時間。
        t = view(name, data, external=True)
        model = read(output(name, "model"))
        z = predict(t, model, np.arange(len(data)), units=False)[0]
        u = life_cube(z)
        ensure(u.shape[1] == len(keys), "事件索引不一致")
        for i, (sid, year) in enumerate(keys):
            results[sid, name, year] = u[:, i, :, None]
    return results
