import numpy as np
import pytest

from qimen_lab.data.splits import ROOT, load
from qimen_lab.natal.moments import is_leap
from qimen_lab.research.confirmation import forecast, model_of
from qimen_lab.research.custody import claim_file, manifest
from qimen_lab.research.study import predict


def test_confirmation_names_require_correct_zone():
    assert claim_file("natal", "annual").name == "oot_natal_annual.json"
    with pytest.raises(PermissionError):
        claim_file("natal", "football")
    with pytest.raises(PermissionError):
        claim_file("dynamic", "../confirmation")
    with pytest.raises(ValueError):
        manifest("confirmation")


@pytest.mark.skipif(
    not all(
        (ROOT / p).exists()
        for p in (
            "models/natal/east_asian.json",
            "data/raw/ziwei-doushu/lib/ziwei/patterns.ts",
            "node_modules/tsx",
        )
    ),
    reason="需要已訓練的發現區模型與本機引擎",
)
def test_held_forecast_requires_no_labels():
    model = model_of("east_asian")
    x = load("east_asian")
    leap = next(i for i, d in enumerate(x.date) if is_leap(int(d)))
    d = x.iloc[[0, 1, leap]].drop(columns=["uid", "y"])
    t, pred, delta = forecast("east_asian", d, model)
    assert "y" not in t.frame and "uid" not in t.frame
    assert len(t.frame) == 3 and delta.shape == (3, len(t.book.rules))
    assert set(t.designs) == {"standard", "leap"}
    for k, p in pred.items():
        assert np.all((p > 0) & (p < 1)), k
    # 鎖定模型不因呼叫順序而異。
    q, _ = predict(t, model, np.array([2, 0, 1]))
    assert all(np.allclose(v[[2, 0, 1]], q[k]) for k, v in pred.items())


def test_cannot_bypass_claim(tmp_path, monkeypatch):
    from qimen_lab.research import custody
    import json

    folder = tmp_path / "state"
    folder.mkdir()
    (folder / "PROJECT_STATE.json").write_text(
        json.dumps({"stage": "Stage 2", "unseal_count": 0, "vault_sealed": True})
    )
    monkeypatch.setattr(custody, "ROOT", tmp_path)
    for source, part in [
        ("cura", "oot"),
        ("annual", "confirmation"),
        ("football", "oot"),
    ]:
        with pytest.raises(PermissionError):
            custody._read(source, part)
