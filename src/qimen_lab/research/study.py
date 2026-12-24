"""預先登記的發現區訓練。最終模型可對沒有標籤的另一個分區推論。"""

import json
from dataclasses import dataclass, field

import numpy as np

from ..data.splits import NATAL, ROOT, folds
from ..natal.catalog import ART, HEALTH, SANHE
from ..natal.matrix import discovery_grid, generate, table
from ..natal.moments import births
from ..natal.native import CACHE
from .astronomy import natal_data
from .baseline import ordinary
from .controls import strata
from .models import baseline_fit, tree_fit, tree_predict
from .sparse import PLAN, Design, fit, screened, single_terms
from .statistics import costs


@dataclass
class Study:
    name: str
    frame: object
    plan: dict
    book: object
    ordinary: np.ndarray
    sky: np.ndarray
    designs: dict
    classic: dict
    masks: dict = field(default_factory=dict)
    extras: dict = field(default_factory=dict)

    def __post_init__(self):
        self.p0 = self.frame.p0.to_numpy(float)
        self.families = np.array([r.family for r in self.book.rules])
        self.active = self.book.mask(*self.plan["active"])
        if not self.designs or not all(
            len(d.rows) == len(self.frame) for d in self.designs.values()
        ):
            raise ValueError("盤與觀察未對位")
        if self.sky.shape[0] != len(self.frame) or not np.all(
            np.isfinite(self.ordinary)
        ):
            raise ValueError("普通或星曆欄位異常")
        if len(self.plan["candidates"]) > PLAN["validation"]["max_stale"]:
            raise ValueError("候選數會超過停止界限")

    def config(self, tag):
        if tag in self.plan["fixed"]:
            return self.designs["standard"], self.book.mask(
                *self.plan["fixed"][tag]
            ) & self.active
        if tag in self.masks:
            return self.designs["standard"], self.masks[tag] & self.active
        if tag in self.designs:
            return self.designs[tag], self.active
        raise ValueError(f"未定義模型 {tag}")


def natal_study(name, d, *, discovery=False, modes=None):
    if name not in NATAL:
        raise ValueError("非命理資料")
    pl = json.loads((ROOT / "configs/natal_trials.json").read_bytes())[name]
    c = table()
    target = HEALTH if name in ("wikidata", "annual") else ART
    if modes is None:
        modes = (
            ("standard", "leap", "boundary", "apparent", "zi")
            if name == "cura"
            else ("standard", "leap")
        )
    designs = {}
    classic = {}
    for tag in modes:
        if discovery:
            g = discovery_grid(name, d, tag)
        else:
            g = generate(list(births(d)), tag, save=False)
        if tag == "standard":
            for k, v in pl["fixed"].items():
                classic["R1-" + k] = (
                    g.score(target, v) / g.reduce(np.ones(len(g.x)))[g.rows]
                )
        designs[tag] = Design(g.mean(), g.rows, g if tag == "boundary" else None)
        del g
    if discovery:
        with np.load(CACHE / f"sky_{name}.npz", allow_pickle=False) as f:
            if not np.array_equal(f["rows"], designs["standard"].rows):
                raise ValueError("星曆沒有對位")
            sky = f["x"][f["rows"]]
    else:
        raw, idx = natal_data(d)
        sky = raw[idx]
    x, z = ordinary(d)
    masks = {
        "no-SS": ~c.mask("SS", "YS"),
        "no-aux": np.array(
            [
                r.family != "NT" and not (r.family == "SH" and r.raw_key in SANHE[14:])
                for r in c.rules
            ]
        ),
    }
    return Study(name, d, pl, c, np.column_stack([x, z]), sky, designs, classic, masks)


def concise(m):
    nonzero = np.flatnonzero(m["coef"])
    return {
        "at": nonzero,
        "values": m["coef"][nonzero],
        "bias": m["bias"],
        "steps": m["iterations"],
        "gap": m["gap"],
    }


def dense(c, width):
    arr = np.zeros(width)
    arr[np.asarray(c["at"], dtype=int)] = c["values"]
    return {"coef": arr, "bias": c["bias"]}


def _check_fold(d, tr, te):
    a, b = d.iloc[tr], d.iloc[te]
    if (
        a.block.max() >= b.block.min()
        or not set(a.uid).isdisjoint(set(b.uid))
        or "parent" in d
        and not set(a.parent).isdisjoint(set(b.parent))
    ):
        raise ValueError("群組或時間穿越")


def _plain(task, tag, tr, y):
    design, mask = task.config(tag)
    return fit(design, tr, y, task.p0[tr], task.families, mask)


def choose(task, tr):
    """折內選擇不讀外窗標籤。不用外窗反饋新增候選。"""
    d = task.frame
    candidates = ["standard", *task.plan["candidates"]]
    windows = []
    for i, j in folds(d.iloc[tr], inner=True):
        a, b = tr[i], tr[j]
        _check_fold(d, a, b)
        windows.append((a, b))
    if len(windows) != PLAN["validation"]["inner"]:
        raise ValueError("內窗不足")
    outcomes = {}
    for tag in candidates:
        design, _ = task.config(tag)
        runs = []
        for a, b in windows:
            y = d.iloc[a].y.to_numpy()
            model = _plain(task, tag, a, y)
            p = design.predict(model, b, task.p0[b])
            ll, bs = costs(d.iloc[b].y, p)
            runs.append([len(b), float(ll.sum()), float(bs.sum())])
        n, l, r = np.array(runs).sum(axis=0)
        outcomes[tag] = {
            "n": int(n),
            "ll": float(l / n),
            "brier": float(r / n),
            "folds": runs,
        }
    best = min(
        candidates,
        key=lambda v: (outcomes[v]["brier"], outcomes[v]["ll"], candidates.index(v)),
    )
    return best, outcomes


def train(task, tr):
    """單次訓練窗，所有剪枝只用 tr 的標籤。"""
    d = task.frame.iloc[tr]
    y = d.y.to_numpy(float)
    p = task.p0[tr]
    best, inner = choose(task, tr)
    fits = {}
    for route in task.plan["trials"]:
        if not route.startswith("R2-") or route in ("R2-nested", "R2-KO"):
            continue
        tag = route[3:]
        m = _plain(task, tag, tr, y)
        fits[route] = {"tag": tag, **concise(m)}
    fits["R2-nested"] = fits["R2-" + best]
    design, mask = task.config(best)
    mo, ks = screened(
        design, tr, y, p, task.families, mask, strata(d, task.name), d.block.to_numpy()
    )
    fits["R2-KO"] = {"tag": best, **concise(mo)}
    tree = tree_fit(task.ordinary[tr], task.sky[tr], y, p)
    center, beta = single_terms(task.designs["standard"], tr, y, p)
    model = {
        "choice": best,
        "inner": inner,
        "sparse": fits,
        "knockoff": ks,
        "tree": tree,
        "single": {"center": center, "beta": beta},
        "n": len(tr),
        "last_block": int(d.block.max()),
    }

    if task.extras.get("telemetry"):
        from ..dynamic.telemetry import train_isolated

        base = task.designs["standard"].predict(
            dense(fits["R2-standard"], len(task.book.rules)), tr, p
        )
        model["telemetry"] = train_isolated(
            task.extras["telemetry"], tr, y, {"T0": p, "R2-standard": base}
        )
    return model


def predict(task, frozen, te, *, unit=False):
    p0 = task.p0[te]
    pred = {"T0": p0}
    for key, values in task.classic.items():
        pred[key] = values[te]
    for key, spec in frozen["sparse"].items():
        v, _ = task.config(spec["tag"])
        model = dense(spec, len(task.book.rules))
        pred[key] = v.predict(model, te, p0)
    pred["R3-sky"] = tree_predict(frozen["tree"], task.ordinary[te], task.sky[te], p0)
    if frozen.get("telemetry"):
        from ..dynamic.telemetry import isolated_predictions

        pred.update(
            isolated_predictions(
                task.extras["telemetry"], frozen["telemetry"], te, pred
            )
        )
    delta = None
    if unit:
        source = task.designs["standard"]
        single = frozen["single"]
        delta = source.x[source.rows[te]].astype(np.float32)
        delta -= np.asarray(single["center"], np.float32)
        delta *= np.asarray(single["beta"], np.float32)
    if not all(np.all(np.isfinite(p)) and len(p) == len(te) for p in pred.values()):
        raise ValueError("樣本外預測不完整")
    return pred, delta


def crossfit(task, progress=False):
    d = task.frame
    n = len(d)
    selected = np.flatnonzero(d.fold.to_numpy() >= 0)
    local = np.full(n, -1, int)
    local[selected] = np.arange(len(selected))
    oof = {}
    details = []
    units = np.zeros((len(selected), len(task.book.rules)), dtype=np.float32)
    seen = np.zeros(n, int)
    trees = []
    for k, (tr, te) in enumerate(folds(d)):
        _check_fold(d, tr, te)
        if progress:
            print(task.name, "外窗", k + 1, len(tr), len(te), flush=True)
        model = train(task, tr)
        pred, delta = predict(task, model, te, unit=True)
        for key, p in pred.items():
            if key not in oof:
                oof[key] = np.full(len(selected), np.nan)
            oof[key][local[te]] = p
        units[local[te]] = delta
        seen[te] += 1
        trees.append((local[te], model.pop("tree")))
        details.append(model)
    if (
        not np.array_equal(seen, (d.fold.to_numpy() >= 0).astype(int))
        or len(details) != 4
    ):
        raise ValueError("外窗遺漏或重複")
    return oof, units, details, trees, selected


def final_train(task):
    d = task.frame
    from .availability import known_at_close

    idx = known_at_close(d)
    model = train(task, idx)
    if task.name == "market":
        model["availability"] = {
            "cut_utc": int(d.ts.max()),
            "purged": len(d) - len(idx),
            "last_settled": int(d.iloc[idx].settled.max()),
        }
        d = d.iloc[idx]
    model["baseline"] = baseline_fit(task.name, d)
    if task.name == "occupation":
        model["categories"] = baseline_fit(task.name, d, categorical=True)
    model.update(source=task.name, features=[r.rule_id for r in task.book.rules])
    return model
