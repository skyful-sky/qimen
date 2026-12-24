import json

import numpy as np

from qimen_lab.fusion.mining import apply_rules, binary, columns, pair_code, pure_pair
from qimen_lab.fusion.protocol import (
    LEDGER,
    PREREG,
    PROPOSALS,
    book,
    design,
    development,
)
from qimen_lab.ledger import read_events
from qimen_lab.research.controls import with_offsets


def test_interactions_orthogonal_to_both_main_effects():
    d = with_offsets("football")
    idx = development("football", d)
    a = design("football", d)[idx]
    selected = columns(book(False), a)
    assert len(selected) == 24
    x = binary(a, selected)
    w = d.p0.to_numpy()[idx]
    w = w * (1 - w)
    count = 0
    for j in range(1, 24):
        z = pair_code(x, (0, j))
        h, n = pure_pair(z, w, 12)
        assert np.max(abs(h)) <= 1 and n.sum() == len(idx)
        assert not np.any(h) or min(n) >= 12
        if np.any(h):
            count += 1
        u = h[z] * w
        assert abs(u.sum()) < 1e-9
        assert abs(u @ x[:, 0]) < 1e-9 and abs(u @ x[:, j]) < 1e-9
    assert count > 0


def test_residual_discovery_registration():
    if not PROPOSALS.exists():
        return
    plan = json.loads(PREREG.read_bytes())
    catalog = json.loads(PROPOSALS.read_bytes())
    registry = {r["exp_id"]: r for r in read_events(LEDGER) if r["event"] == "register"}
    assert set(catalog) == {n for n, m in plan.items() if m["mining"]}
    for name, s in catalog.items():
        assert len(s["ebm"]) == 12 and s["n"] == plan[name]["initial_n"]
        assert sum(r["school"] == "FAST" for r in s["rules"]) == 276
        for r in s["rules"]:
            assert (
                r["condition"]
                in registry["G2C-" + name + "-" + r["rule_id"]]["hypothesis"]
            )
    d = with_offsets("football")
    x = design("football", d)[:30]
    p, v = apply_rules(catalog["football"], x, d.p0.to_numpy()[:30])
    assert v.shape == (30, len(catalog["football"]["rules"]))
    assert set(p) == {"R4-EBM", "R4-RuleFit"}
    assert np.isfinite(v).all()
