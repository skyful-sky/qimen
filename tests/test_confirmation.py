"""保管和報價隔離的真實摘要核對。測試不可打開任何尚未授權的保留資料。"""

from copy import deepcopy
import json

import numpy as np
import pandas as pd
import pytest

from qimen_lab.data.splits import ROOT, OPEN, NAMES, local_custody, verify
from qimen_lab.gates import first_stage_evidence


def test_reserved_partitions_never_enter_training():
    if not local_custody():
        return
    for name in NAMES:
        if name == "market" and not (OPEN / "market.parquet").exists():
            continue
        meta = verify(name)
        p = meta["parts"]
        assert p["discovery"]["last_block"] < p["oot"]["first_block"]
        assert p["oot"]["last_block"] < p["confirmation"]["first_block"]
        assert set(p["discovery"]["folds"]) == {"-1", "0", "1", "2", "3"}
        assert set(p["oot"]["folds"]) == {"4"} and set(p["confirmation"]["folds"]) == {
            "5"
        }


@pytest.mark.skipif(not (OPEN / "market.parquet").exists(), reason="市場時間窗尚未封裝")
def test_public_market_anchor_invariants():
    d = pd.read_parquet(OPEN / "market.parquet")
    assert (d.opened <= d.quote_time).all()
    assert (d.quote_time + d.resolution <= d.ts).all()
    assert (d.settled > d.ts).all()
    assert (d.ts + 24 * 3600 == d.scheduled).all()
    assert (d.ts - d.quote_time).between(0, 14 * 86400).all()
    assert d.quote.between(0, 1).all() and d.parent.notna().all()
    assert d.groupby("parent").ts.nunique().max() == 1
    assert d.groupby("parent").fold.nunique().max() == 1
    assert not {"token", "price_final", "id", "title", "volume"}.intersection(d)
    p = pd.read_parquet(OPEN / "offsets/market.parquet")
    assert p.uid.equals(d.uid) and np.array_equal(d.quote.clip(0.001, 0.999), p.p0)


def test_fail_closed_calibration_and_evidence():
    state = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    if not state.get("discovery_sealed") or state["gates"]["G1"]["status"] != "passed":
        return
    at_gate = deepcopy(state)
    at_gate.update(vault_sealed=True, unseal_count=0)
    assert first_stage_evidence(ROOT, at_gate)
    altered = deepcopy(at_gate)
    altered["gates"]["G1"]["ece"]["wikidata"] = 0.05
    assert not first_stage_evidence(ROOT, altered)
    altered = deepcopy(at_gate)
    altered["discovery_sha256"] = ""
    assert not first_stage_evidence(ROOT, altered)
