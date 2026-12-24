import json

import numpy as np
import pytest

from qimen_lab.data.splits import DYNAMIC, ROOT, load
from qimen_lab.dynamic.catalog import table
from qimen_lab.dynamic.matrix import blind_frame, dynamic_study, modes
from qimen_lab.dynamic.telemetry import at_times, indexed, measurements
from qimen_lab.ledger import read_events
from qimen_lab.research.controls import with_offsets


def test_dynamic_preregistered():
    plan = json.loads((ROOT / "configs/dynamic_trials.json").read_bytes())
    trials = {
        r["exp_id"]
        for r in read_events(ROOT / "experiments/forking_paths_ledger.jsonl")
        if r["event"] == "register"
    }
    assert set(plan) == set(DYNAMIC)
    for name, d in plan.items():
        assert len(d["candidates"]) == 5 and set(d["candidates"]) <= set(modes(name))
        assert (
            "opened" in d["candidates"]
            if name == "market"
            else "apparent" in d["candidates"]
        )
        assert all(f"G2B-M-{name}-{m}" in trials for m in d["trials"])
        assert {r.rule_id for r in table().rules} == {
            k for g in d["units"].values() for k in g
        }
        assert all(not k.startswith("ENV-") for k in d["candidates"])


def test_separate_objective_telemetry():
    d = blind_frame("football", load("football"))
    env = measurements("football", d)
    assert set(env) == {"kp", "weather"}
    for k, v in env.items():
        np.testing.assert_array_equal(v.available, d.lat.notna())
        assert np.all(v.design.x[~v.available] == 0)
    md, x = indexed("kp")
    ix = (d.ts - md["utc_start"]) // 10800 - 1
    assert np.all(md["utc_start"] + (ix + 1) * 10800 <= d.ts)
    active = env["kp"].available
    np.testing.assert_array_equal(env["kp"].design.x[active, 0], x[ix[active], 0] >= 15)
    np.testing.assert_array_equal(
        env["kp"].design.x[active, 1], (x[ix[active], 0] - x[ix[active] - 1, 0]) >= 6
    )
    w = at_times(
        "weather", d.ts.to_numpy() // 3600 * 3600, d.lat.to_numpy(), d.lon.to_numpy()
    )
    np.testing.assert_array_equal(w.design.x, env["weather"].design.x)
    assert not measurements("market", load("market"))


@pytest.mark.parametrize("name", DYNAMIC)
def test_blind_inputs_and_boundary(name):
    d = with_offsets(name).iloc[:3]
    x = blind_frame(name, d)
    assert not set(x) & {
        "home",
        "away",
        "settled",
        "magnitude",
        "ref",
        "y",
        "resolution",
        "home_goals",
        "away_goals",
        "quote_time",
    }
    task = dynamic_study(name, x.assign(p0=d.p0))
    assert task.sky.shape == (len(x), 120 + int(name != "market"))
    assert task.ordinary.shape[0] == len(x)
    assert set(task.designs) == set(modes(name))
    g = task.designs["boundary"].points
    np.testing.assert_allclose(g.x[1::3], task.designs["standard"].x)
    assert np.all(
        task.designs["boundary"].x
        == g.x[::3] * 0.25 + g.x[1::3] * 0.5 + g.x[2::3] * 0.25
    )
    assert not set(task.plan["active"]) & {"weather", "kp"}
