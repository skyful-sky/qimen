import json

import pytest

from qimen_lab.expansion.custody import STATE, guard_final, inputs, ticket
from qimen_lab.expansion.execution import output
from qimen_lab.expansion.partition import active
from qimen_lab.expansion.protocol import FREEZE
from qimen_lab.expansion.receipts import verify


def test_custody_scopes_not_interchangeable():
    assert not any(
        n.startswith(("data/restricted/", "data/vault_sealed/", "data/confirmation/"))
        for n in inputs()
    )
    for name in active():
        assert (
            len(
                {
                    ticket(name, k, b)
                    for k in ("oot", "confirmation")
                    for b in (True, False)
                }
            )
            == 4
        )
    with pytest.raises(PermissionError):
        ticket("../", "oot")
    with pytest.raises(PermissionError):
        ticket(active()[0], "discovery")
    with pytest.raises(PermissionError):
        output(active()[0], "confirmation")
    if json.loads(STATE.read_bytes()).get("unseal_hold"):
        with pytest.raises(PermissionError):
            guard_final()


def test_claim_set_complete():
    if not FREEZE.exists() or not any(ticket(k, "oot").exists() for k in active()):
        return
    result = verify(history=False)
    assert result["tasks"] == 30 and result["reserved"] == 1863


def test_missing_slots_are_part_of_correction():
    import numpy as np

    from qimen_lab.expansion.analysis import corrected, production
    from qimen_lab.expansion.protocol import PLAN
    from qimen_lab.research.statistics import adjust

    a = [0.0001, 0.001, 0.05, 1.0]
    for method in ("holm", "bh"):
        assert np.array_equal(
            corrected(a, 101, method), adjust(a + [1.0] * 97, method)[: len(a)]
        )
    with pytest.raises(PermissionError):
        corrected(a, 2)
    # 僅測邏輯門檻與順位，不建立任何模擬事件。
    allow = {"pass": True, "bss": 0.01, "brier": 0.10}
    deny = dict(allow, **{"pass": False})
    early = {k: allow for k in PLAN["production"]}
    later = {**early, PLAN["production"][0]: deny}
    assert production(early, later) == "T0"
    assert production(early, early) == PLAN["production"][0]
