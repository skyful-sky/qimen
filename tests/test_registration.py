import json

from qimen_lab.data.splits import ROOT, NATAL
from qimen_lab.ledger import read_events
from qimen_lab.natal.matrix import table


def test_preplanned_matrix():
    plan = json.loads((ROOT / "configs/natal_trials.json").read_bytes())
    trials = {
        e["exp_id"]
        for e in read_events(ROOT / "experiments/forking_paths_ledger.jsonl")
        if e["event"] == "register"
    }
    assert set(plan) == set(NATAL)
    for name, d in plan.items():
        assert len(d["candidates"]) <= 5
        assert {f"G2A-M-{name}-{m}" for m in d["trials"]} <= trials
        assert set(d["units"]) == set(d["active"])
        assert {r.rule_id for r in table().rules if r.family in d["active"]} == {
            r for rs in d["units"].values() for r in rs
        }
        assert ("Qimen" in d["fixed"]) == (name == "cura")
        assert ("YS" in d["units"]) == (name == "annual")
