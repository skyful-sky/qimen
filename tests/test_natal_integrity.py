import json
from hashlib import sha256
from qimen_lab.data.common import ROOT
from qimen_lab.data.splits import NATAL
from qimen_lab.gates import model_stage_evidence
from qimen_lab.natal.matrix import table


def test_missing_oot_evidence_cannot_advance(tmp_path):
    s = {
        "vault_sealed": True,
        "unseal_count": 0,
        "gates": {"G2-A": {"status": "passed"}},
    }
    assert not model_stage_evidence(tmp_path, s, "G2-A")
    assert not model_stage_evidence(tmp_path, s, "G3")


def test_locked_natal_artifacts_have_matching_provenance():
    def read(p):
        return json.loads((ROOT / p).read_bytes())

    for name in NATAL:
        info = read(f"reports/natal/{name}_inner.json")
        w = ROOT / f"models/natal/{name}.json"
        assert info["model_sha256"] == sha256(w.read_bytes()).hexdigest()
        model = read(w)
        assert model["features"] == [r.rule_id for r in table().rules]
        assert model["choice"] == info["choice"]
        assert len(info["folds"]) == 4
        assert all(x["n"] < model["n"] for x in info["folds"])
        assert all(len(v["folds"]) == 3 for v in model["inner"].values())
        p = ROOT / f"data/oof/{name}.parquet"
        if name == "cura":
            assert not p.exists()
        else:
            assert info["oof_sha256"] == sha256(p.read_bytes()).hexdigest()
        check = read("reports/natal/forecast_checks.json")[name]
        assert check["maximum_difference"] < 1e-7 and check["shapes"] == 489
