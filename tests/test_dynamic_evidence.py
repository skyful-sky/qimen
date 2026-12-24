import hashlib
import json

import numpy as np
import pandas as pd
import pytest

from qimen_lab.data.splits import DYNAMIC, ROOT
from qimen_lab.dynamic.catalog import table
from qimen_lab.dynamic.matrix import features_path
from qimen_lab.dynamic.telemetry import TYPES
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.execution import load_oof
from qimen_lab.research.sparse import PLAN


def read(rel):
    return json.loads((ROOT / rel).read_bytes())


@pytest.mark.parametrize("name", DYNAMIC)
def test_dynamic_separation_and_support(name):
    folder = ROOT / "reports/dynamic"
    if not (folder / "fit_checks.json").is_file():
        pytest.skip("尚未完成動態發現")
    d = with_offsets(name)
    source = read(f"models/dynamic/{name}.json")
    oof = load_oof(name, d)
    arr = pd.read_parquet(features_path(name))
    assert len(arr) == len(d)
    assert list(arr) == [r.rule_id for r in table().rules] == source["features"]
    assert set(np.unique(arr.to_numpy())) <= set((-1, 0, 1))
    assert oof.shape[0] == int((d.fold >= 0).sum())
    assert np.isfinite(oof).all().all()
    assert all(0.001 <= v <= 0.999 for v in (oof.min().min(), oof.max().max()))
    assert not any(k.startswith("ENV-") for k in source["sparse"])
    assert set(source.get("telemetry", {})) == {
        f"ENV-{k}-{t}" for k in TYPES[name] for t in ("T0", "R2")
    }
    a = read(f"reports/dynamic/{name}_oof.json")
    assert set(a["exposure"]) == set(TYPES[name])
    assert a["shift"]["permutations"] == PLAN["validation"]["permutations"] == 1000
    assert 0 <= a["shift"]["moved_share"] <= 1
    if name == "market":
        assert (
            source["availability"]["last_settled"] < source["availability"]["cut_utc"]
        )
        assert source["availability"]["purged"] == 118
    if name == "quake":
        assert a["paired"]["T0"]["concordance"] == 0.5
        assert a["paired"]["T0"]["n"] * 2 == len(oof)
    if name == "football":
        miss = d[d.fold >= 0].lat.isna().to_numpy()
        for k in TYPES[name]:
            np.testing.assert_array_equal(
                oof[f"ENV-{k}-R2"][miss], oof["R2-standard"][miss]
            )
            np.testing.assert_array_equal(oof[f"ENV-{k}-T0"][miss], oof["T0"][miss])


def test_oot_hashes_and_engine_count():
    audit = read("reports/dynamic/engine_audit.json")
    assert audit["matched"] == audit["denominators"]
    assert len(audit["matched"]) == 13 and audit["n"] == 242
    state = read("state/PROJECT_STATE.json")
    if state["gates"]["G2-B"].get("status") != "passed":
        return
    ref = state["gates"]["G2-B"]["freeze_sha256"]
    assert (
        hashlib.sha256(
            (ROOT / "configs/dynamic_oot_freeze.json").read_bytes()
        ).hexdigest()
        == ref
    )
    total = 0
    for name in DYNAMIC:
        out = read(f"reports/dynamic/{name}_oot.json")
        claim = read(f"state/oot_dynamic_{name}_pred.json")
        assert claim["prediction_sha256"] == out["prediction_sha256"]
        assert claim["freeze_sha256"] == ref == out["freeze_sha256"]
        assert out["shift"]["permutations"] == 1000 and set(out["exposure"]) == set(
            TYPES[name]
        )
        total += len(out["rules"]) + len(out["models"])
    assert state["gates"]["G2-B"]["family_size"] == total == 1228
