"""分割驗證僅使用確實存在的公開發現資料。"""

import json

import numpy as np
import pytest

from qimen_lab.data.splits import ROOT, load
from qimen_lab.expansion.outcomes import PLAN, TASKS, contrast, rank
from qimen_lab.expansion.partition import MANIFEST, check_forward, cuts, indices, inner


def test_public_calendar_and_person_boundary():
    d = load("occupation")
    d["band"] = d.block // 5 * 5
    b = cuts(d.band, 4, 0.4, 4)
    assert len(b) == len(set(b)) == 4
    d["fold"] = np.searchsorted(b, d.band, side="right") - 1
    tests = []
    for tr, te in indices(d):
        for a, v in inner(d, tr):
            assert set(a).isdisjoint(v)
            assert not set(te).intersection(set(a) | set(v))
        tests.extend(te.tolist())
        with pytest.raises(PermissionError):
            check_forward(d, tr, tr)
    assert np.array_equal(np.flatnonzero(d.fold >= 0), tests)
    assert len(set(rank("exposure", u) % 5 for u in d.uid[:100])) == 5
    with pytest.raises(ValueError):
        cuts(d.band, 10, 0.4, 4)


def test_only_explicit_opposed_concepts():
    c = PLAN["constants"]
    assert contrast(set(), c["accident"], c["natural"]) is None
    assert contrast(set(c["accident"]), c["accident"], c["natural"]) == 1
    assert contrast(set(c["natural"]), c["accident"], c["natural"]) == 0
    assert (
        contrast(set(c["natural"] + c["accident"]), c["accident"], c["natural"]) is None
    )
    assert set(c["divorce"]) == {93190} and not set(c["divorce"]) & set(c["death"])
    assert len(TASKS) == 33 and len(TASKS) == len(set(TASKS))


def test_hold_and_immutable_observation_summary():
    state = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    if state.get("substage") == "Stage 4.5":
        assert (
            state["vault_sealed"]
            and state["unseal_count"] == 0
            and state["unseal_hold"] is True
        )
    if not MANIFEST.exists():
        return
    m = json.loads(MANIFEST.read_bytes())
    assert m["overlap"] == 0 and m["summary"]["purged_all_jan1"]
    assert set(m["datasets"]) == set(TASKS)
    for k, a in m["datasets"].items():
        times = [a["parts"][p] for p in ("discovery", "oot", "confirmation")]
        assert a["before"] >= a["n"] == sum(t["rows"] for t in times)
        for x, y in zip(times, times[1:]):
            if x["rows"] and y["rows"]:
                assert x["last"] < y["first"]
