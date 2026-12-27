"""在公開足球折外機率上測試資料縮減與空組保護，不使用競賽或終期。"""

import sys
from types import SimpleNamespace

import numpy as np

from audit.observe import CODES, ROUTES, Recorder, directions, subgroup
from qimen_lab.expansion.execution import pack
from qimen_lab.fusion.protocol import design
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.execution import load_oof
from qimen_lab.research.sparse import Design
from qimen_lab.terminal.contest_eval import panel, shifts
from qimen_lab.terminal.projection import Forecast, Item
from qimen_lab.terminal.transfer import S


def test_observation_does_not_change_frozen_metrics():
    d = with_offsets("football")
    n = 16
    pred = load_oof("football", d).iloc[:n]
    d = d[d.fold >= 0].iloc[:n]
    scores = np.broadcast_to(pred.T0.to_numpy()[:, None], (len(ROUTES), n, S)).copy()
    for j in range(S):
        scores[3, :, j] = np.roll(pred["R1-Meihua"].to_numpy(), j)
    proba = np.stack([1 - scores, scores], axis=-1)
    cases = [Item(str(k), str(k), None, 0, None, 2) for k in d.uid]
    fc = Forecast(
        cases,
        proba,
        proba[:, :, 0].argmax(axis=-1),
        ["完整投影"] * n,
        np.ones(n, bool),
        np.zeros(n, bool),
    )
    args = fc, np.arange(n), d.y.to_numpy(int), shifts(d.uid.to_numpy())
    ordinary = panel(*args, pooled=False)
    audit = Recorder()
    with audit.observe():
        actual = panel(*args, pooled=False)
    assert not audit.errors and not audit.buffer
    assert pack(ordinary) == pack(actual)
    assert all(sys.monitoring.get_local_events(3, c) == 0 for c in CODES)
    assert len(audit.panels) == 1
    result = audit.panels["gold"]
    assert result["mapped"]["n"] == n
    assert result["specific"][ROUTES[-1]]["n"] == 0
    for key in ROUTES[1:]:
        full = ordinary["models"][key]
        part = result["mapped"]["models"][key]
        for k in (
            "changed",
            "raw",
            "accuracy",
            "logloss",
            "brier",
            "ece",
            "bss",
            "delta_ll",
        ):
            np.testing.assert_allclose(full[k], part[k], atol=1e-13)
        if not key.startswith("T0-"):
            for k in ("perm_bss", "perm_ll", "perm_p", "null_bss", "null_delta_ll"):
                np.testing.assert_allclose(full[k], part[k], atol=1e-13)
    assert result["any_changed"]["n"] == ordinary["coverage"]["any_changed"]
    assert (
        result["specific"][ROUTES[3]]["n"] == ordinary["models"][ROUTES[3]]["changed"]
    )
    assert subgroup(np.array([True]), np.array([0]), None, None, None) == {
        "n": 1,
        "subjects": 1,
    }
    assert subgroup(np.array([False]), np.array([0]), None, None, None) == {
        "n": 0,
        "subjects": 0,
    }


def test_direction_uses_only_real_open_rule_matrix():
    name = "football"
    d = with_offsets(name)
    x = design(name, d)
    take = d.fold.to_numpy() >= 0
    task = SimpleNamespace(
        name=name, frame=d[take], designs={"standard": Design.plain(x[take])}
    )
    out = directions(task, life=False)["All"]
    assert out["n"] == 10459
    assert out["posthoc"] == out["reversed"] == out["both"] == 1
