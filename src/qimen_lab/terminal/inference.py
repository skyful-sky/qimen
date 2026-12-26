"""普通機率和凍結模型在相同列上的配對比較。"""

from __future__ import annotations

import numpy as np
from scipy.stats import binomtest
from scipy.stats import t as student

from ..research.statistics import costs, prob
from ..vault import ensure
from . import PLAN


def exact(h, ref, active=None):
    """模型勝出的一尾精確 McNemar。二元平手不強判，另列分母。"""
    h, ref = np.asarray(h, bool), np.asarray(ref, bool)
    if active is not None:
        h, ref = h[active], ref[active]
    won = int(np.sum(h & ~ref))
    lost = int(np.sum(~h & ref))
    p = (
        binomtest(won, won + lost, 0.5, alternative="greater").pvalue
        if won + lost
        else 1.0
    )
    return dict(p=float(p), wins=won, losses=lost, comparable=len(h))


class Resample:
    """所有方法共用同一份群集抽樣計數。抽一群時保留該群的全部列。"""

    def __init__(self, groups):
        labels, self.index = np.unique(groups, return_inverse=True)
        self.n = len(labels)
        rng = np.random.default_rng(PLAN["seed"])
        self.draw = rng.multinomial(
            self.n, np.full(self.n, 1 / self.n), size=PLAN["bootstrap"]
        ).astype(float)
        self.sizes = self.draw @ np.bincount(self.index)

    def sum(self, a):
        return self.draw @ np.bincount(self.index, weights=np.asarray(a, float))

    def interval(self, a):
        return np.quantile(a, [0.025, 0.975]).tolist() if self.n > 1 else None

    def paired(self, losses, ref, hit, hit0):
        ll, b = losses
        ll0, b0 = ref
        diff = np.asarray(hit, float) - np.asarray(hit0, float)
        return dict(
            clusters=self.n,
            draws=len(self.draw),
            bss=self.interval(self.sum(b0 - b) / self.sum(b0)),
            delta_ll=self.interval(self.sum(ll0 - ll) / self.sizes),
            delta_accuracy=self.interval(self.sum(diff) / self.sizes),
            accuracy=self.interval(self.sum(hit) / self.sizes),
        )

    def test(self, b, b0, identical):
        """多分類 Brier 和相對改進的群集影響函數，與二元檢定同界。"""
        effect = (b0 - b).sum() / b0.sum()
        if self.n < 2 or identical:
            return dict(
                p=1.0,
                tost_p=1.0,
                ci90=None,
                ci95=None,
                clusters=self.n,
                identical=identical,
            )
        x = np.bincount(self.index, weights=(b0 - b) - effect * b0)
        se = np.sqrt(self.n / (self.n - 1) * x.dot(x)) / b0.sum()

        def upper(v):
            return (
                float(student.sf(v / se, self.n - 1)) if se >= 1e-15 else float(v <= 0)
            )

        def ci(level):
            h = student.ppf((1 + level) / 2, self.n - 1) * se
            return [effect - h, effect + h]

        margin = PLAN["margin"]
        return dict(
            p=upper(effect),
            tost_p=max(upper(margin - effect), upper(margin + effect)),
            ci90=ci(0.9),
            ci95=ci(0.95),
            clusters=self.n,
            identical=False,
            bss_se=se,
        )


def binary_pairs(y, pred, groups, pairs):
    boot = Resample(groups)
    losses = {k: costs(y, p) for k, p in pred.items()}
    hits = {
        k: np.where(prob(p) == 0.5, 0.5, ((prob(p) > 0.5) == y).astype(float))
        for k, p in pred.items()
    }
    links = {k: (k, "T0") for k in pred if k != "T0"}
    links.update(pairs)
    comparisons = {}
    for k, (a, b) in links.items():
        active = (hits[a] != 0.5) & (hits[b] != 0.5)
        comparisons[k] = dict(
            bootstrap=boot.paired(losses[a], losses[b], hits[a], hits[b]),
            mcnemar=exact(hits[a], hits[b], active),
        )
    return comparisons


def adjust_all(sources, panels, life):
    """主要推斷含所有方法、對比及逐項檢定。命中率也按完整分母保守校正。"""
    ensure(
        set(sources) == set(PLAN["sources"]) and set(panels) == set(PLAN["strata"]),
        "終期來源不完整",
    )
    for key, spec in PLAN["sources"].items():
        block = sources[key]
        ensure(
            set(block["models"]) == set(spec["models"])
            and len(block["rules"]) == spec["rules"],
            "終期檢定名冊未對位",
        )
    for panel in panels.values():
        ensure(
            set(panel["models"]) == set(PLAN["models"][1:]) and not panel["rules"],
            "選項比較不完整",
        )
    from ..expansion.analysis import adjust_family
    from ..expansion.partition import active, metadata
    from ..expansion.protocol import registered

    ensure(
        set(life) == set(registered()) == set(PLAN["life_tests"]), "新增終期名冊不完整"
    )
    datasets = metadata()["datasets"]
    allowed = set(active())
    missing = 0
    rows = {**sources, **panels}
    for name, spec in registered().items():
        n = datasets[name]["parts"]["confirmation"]["rows"]
        block = life[name]
        if name not in allowed or not n:
            ensure(block is None, "未通過切分門檻或空段不可評分")
            missing += PLAN["life_tests"][name]
            continue
        ensure(
            block
            and block["n"] == n
            and block["source"] == name
            and set(block["models"]) == set(spec["predictions"]) | set(spec["pairs"])
            and set(block["rules"]) == {k for g in spec["units"].values() for k in g},
            "新增終期任務對位錯誤",
        )
        rows["life/" + name] = block
    size = PLAN["terminal_tests"] + PLAN["mcq_tests"]
    observed = adjust_family(rows, size)
    ensure(observed + missing == size, "多重比較分母不正確")
    return dict(denominator=size, observed=observed, missing=missing)
