import numpy as np

from qimen_lab.fusion.protocol import LEDGER, MODELS, PLAN
from qimen_lab.fusion.summary import DEPLOY, adjusted, deployment
from qimen_lab.ledger import read_events
from qimen_lab.research.custody import read_json
from qimen_lab.vault import sha256


def test_registered_fusion_statistics_and_nonnegative_weights():
    rows = adjusted()
    assert read_json(DEPLOY) == deployment(rows)
    log = {r["exp_id"]: r for r in read_events(LEDGER) if r["event"] == "close"}
    seen = 0
    for name, r in rows.items():
        path = MODELS / (name + ".json")
        assert sha256(path) == r["model_sha256"]
        model = read_json(path)
        assert model["folds"][0]["train"] == 0
        assert model["folds"][0]["model"]["gate"]["cold"]
        for fit in [model["final"], *[v["model"] for v in model["folds"]]]:
            for which in ["base", "mix"]:
                d = fit[which]
                assert min(d["beta"]) >= 0 and sum(d["beta"]) <= 1 + 1e-9
                assert not any(k.startswith(("INC-", "ENV-")) for k in d["keys"])
            assert np.all(np.diff(fit["gate"].get("rates", [])) >= 0)
        assert np.allclose(
            [x["coverage"] for x in r["selective"]["grid"]],
            PLAN["consensus"]["coverage"],
        )
        for k, v in {**r["rules"], **r["models"]}.items():
            event = log[f"G2C-{name}-{k}"]
            assert (v["p"], v["bh"], v["bss"]) == (
                event["raw_p"],
                event["fdr_q"],
                event["bss_vs_track0"],
            )
            seen += 1
    assert seen == 2634
