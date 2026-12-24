import json

import numpy as np
import pytest
from scipy.special import expit, logit

from qimen_lab.data.splits import ROOT
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.evaluation import pvalue, score_placebo
from qimen_lab.research.models import baseline_fit, baseline_predict, update_categories
from qimen_lab.research.sparse import Design, fit, knockoff_q
from qimen_lab.research.study import _check_fold, concise, dense


def test_exchange_score_inverse_is_exact():
    s = np.array([0.18, -0.32, 0.14])
    M = np.eye(3)
    pi = np.array([[0, 1, 2], [1, 2, 0], [2, 0, 1]])
    p, a, q = score_placebo(s, M, pi)
    brute = np.stack([s @ (M[ix] - M.mean(axis=0)) for ix in pi])
    assert np.allclose(a, brute[0])
    assert np.allclose(p, pvalue(brute, a))
    assert np.allclose(q, np.quantile(brute, [0.025, 0.5, 0.975], axis=0))
    assert pvalue(np.zeros(1000), 0.0) == 1


def test_knockoff_plus_conservative_and_threshold():
    assert np.all(knockoff_q([0.2, -0.1, 0.0]) == 1)
    assert np.allclose(knockoff_q(np.ones(20)), 0.05)
    assert np.all(knockoff_q(-np.ones(20)) == 1)


def test_fit_training_only_and_fold_checks():
    if not (ROOT / "data/features/east_asian_atlas.parquet").exists():
        pytest.skip("需要公開矩陣")
    import pandas as pd

    def read(suffix):
        return pd.read_parquet(
            ROOT / f"data/features/east_asian_{suffix}.parquet"
        ).to_numpy()

    frame = with_offsets("east_asian")
    train = np.flatnonzero(frame.fold < 0)
    d = frame.iloc[train]
    mapping = read("index").ravel()
    x = read("atlas")[:, :6].astype(np.float64) / 24
    design = Design(x, mapping)
    y = d.y.to_numpy()
    p = d.p0.to_numpy()
    group = ["ZP"] * x.shape[1]
    mask = np.ones(len(group), bool)
    a = fit(design, train, y, p, group, mask)
    b = fit(Design.plain(x[mapping]), train, y, p, group, mask)
    stored = dense(concise(a), x.shape[1])
    assert np.allclose(
        design.predict(stored, train, p),
        expit(logit(p) + x[mapping[train]] @ a["coef"] + a["bias"]),
        atol=1e-6,
    )
    assert np.allclose(a["coef"], b["coef"], atol=1e-6)
    with pytest.raises(ValueError):
        fit(design, train, y[:-1], p, group, mask)
    with pytest.raises(ValueError):
        _check_fold(frame, train, train)
    ordinary = baseline_fit("east_asian", d)
    moved = json.loads(json.dumps(ordinary))
    assert np.allclose(baseline_predict(moved, d), baseline_predict(ordinary, d))


def test_multinomial_mass():
    ps = np.arange(1, 11)[None, :] / 55.0
    y = update_categories(ps, np.array([0.25]))
    assert np.isclose(y[0, 0], 0.25) and np.isclose(y.sum(), 1.0)
    assert np.allclose(y[:, 2:] / y[:, 1:-1], ps[:, 2:] / ps[:, 1:-1])
