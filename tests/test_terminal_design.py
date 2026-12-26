import numpy as np
import pytest
from scipy.stats import binomtest

from qimen_lab.data.splits import NAMES, ROOT
from qimen_lab.ledger import read_events
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.custody import final_once, read_json
from qimen_lab.research.execution import load_oof
from qimen_lab.research.statistics import cluster_test, costs
from qimen_lab.terminal import PLAN
from qimen_lab.terminal.inference import Resample, binary_pairs, exact


def test_terminal_coverage_no_fishing():
    log = {
        x["exp_id"]
        for x in read_events(ROOT / "experiments/forking_paths_ledger.jsonl")
        if x["event"] == "register"
    }
    assert {"G2C-Final-" + k for k in NAMES} <= log
    assert {"G2C-Bridge-" + k for k in PLAN["models"]} <= log
    counts = 0
    for k in NAMES:
        spec = PLAN["sources"][k]
        sub = "natal" if (ROOT / f"models/natal/{k}.json").is_file() else "dynamic"
        early = read_json(ROOT / f"reports/{sub}/{k}_oof.json")
        later = read_json(ROOT / f"reports/fusion/{k}.json")
        assert set(spec["models"]) == early["models"].keys() | later["models"].keys()
        assert spec["rules"] == len(early["rules"]) + len(later["rules"])
        counts += len(spec["models"]) + spec["rules"]
    from qimen_lab.expansion.protocol import registered, count

    assert counts == PLAN["original"]["terminal_tests"] == 6131
    assert PLAN["original"]["mcq_tests"] == (PLAN["original"]["models"] - 1) * 4 == 236
    assert PLAN["life_tests"] == {k: count(v) for k, v in registered().items()}
    assert {"G2C-Final-" + k for k in PLAN["life_tests"]} <= log
    assert PLAN["terminal_tests"] == counts + sum(PLAN["life_tests"].values()) == 24572
    assert (len(PLAN["models"]) - 1) * len(PLAN["strata"]) == PLAN["mcq_tests"] == 300
    assert len(set(PLAN["models"])) == 76


def test_real_grouped_resampling_and_paired_inference():
    d = with_offsets("football")
    p = load_oof("football", d)
    rows = d[d.fold >= 0].iloc[:180]
    y = rows.y.to_numpy()
    base = rows.p0.to_numpy()
    a = p["R2-standard"].to_numpy()[: len(y)]
    g = rows.block.to_numpy()
    ll, b = costs(y, a)
    _, b0 = costs(y, base)
    ref = cluster_test(y, a, base, g)
    boot = Resample(g)
    observed = boot.test(b, b0, False)
    for key in ["ci90", "ci95", "tost_p", "p", "clusters"]:
        np.testing.assert_allclose(observed[key], ref[key])
    assert boot.draw.shape == (5000, len(np.unique(g)))
    assert (boot.draw.sum(axis=1) == boot.n).all()
    np.testing.assert_allclose(boot.sum(np.ones(len(y))), boot.sizes)
    x = binary_pairs(y, {"T0": base, "R2-standard": a}, g, {})["R2-standard"]
    assert x["bootstrap"]["clusters"] == boot.n
    assert x["bootstrap"]["bss"] == boot.interval(boot.sum(b0 - b) / boot.sum(b0))
    assert exact(y, y)["p"] == 1
    win = (a > 0.5) == y
    hit = (base > 0.5) == y
    n = int((win != hit).sum())
    if n:
        assert exact(win, hit)["p"] == pytest.approx(
            binomtest(int((win & ~hit).sum()), n, alternative="greater").pvalue
        )


def test_final_sources_closed_before_claim_and_after_receipt(tmp_path, monkeypatch):
    import json

    from qimen_lab.research import custody

    monkeypatch.setattr(custody, "ROOT", tmp_path)
    (tmp_path / "state").mkdir()
    (tmp_path / "reports").mkdir()

    def state(s):
        (tmp_path / "state/PROJECT_STATE.json").write_text(
            json.dumps(dict(stage=s, vault_sealed=True, unseal_count=0))
        )

    state("Stage 4")
    with pytest.raises(PermissionError, match="尚未進入終期"):
        final_once("football")
    state("Stage 5")
    with pytest.raises(PermissionError, match="缺終期申領"):
        final_once("football")
    (tmp_path / "state/gate3_claim.json").touch()
    (tmp_path / "reports/gate3_vault_receipt.json").touch()
    with pytest.raises(PermissionError, match="已有收據"):
        final_once("football")
    assert not (tmp_path / "state/final_football.json").exists()
