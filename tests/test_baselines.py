"""用公開比賽及匿名日精度資料核對指標與特徵隔離。"""

import numpy as np
import pandas as pd
import pytest

from qimen_lab.data.splits import OPEN
from qimen_lab.research.baseline import ordinary
from qimen_lab.research.statistics import adjust, cluster_test, metrics, prob


def test_real_calibration_brier():
    x = pd.read_parquet(OPEN / "football.parquet")
    x = x[x.fold >= 0]
    y = x.y.to_numpy()
    p = x.closing.to_numpy()
    m = metrics(y, p, p, calibration=True)
    assert m["brier"] == pytest.approx(np.mean((p - y) ** 2))
    assert m["bss"] == 0 and m["delta_ll"] == 0
    assert sum(b["n"] for b in m["reliability"]) == len(p)
    assert abs(p.mean() - y.mean()) <= m["ece"] + 1e-12
    assert cluster_test(y, p, p, x.block)["equivalent"]
    with pytest.raises(ValueError):
        prob([float("nan")])


def test_ordinary_whitelist():
    x = pd.read_parquet(OPEN / "wikidata.parquet").iloc[:400]
    a, b = ordinary(x)
    c, d = ordinary(x.drop(columns=["y", "uid", "block", "fold"]))
    assert np.array_equal(a, c) and np.array_equal(b, d)
    assert (a[:, 0] == x.date // 10000).all() and (a[:, 1] - a[:, 0] == 60).all()


def test_multiplicity_order():
    assert adjust([0.04, 0.01, 0.03]).tolist() == pytest.approx([0.06, 0.03, 0.06])
    assert adjust([0.04, 0.01, 0.03], "bh").tolist() == pytest.approx(
        [0.04, 0.03, 0.04]
    )
    with pytest.raises(ValueError):
        adjust([1.01])


def test_conditional_shuffle_is_bijective():
    from qimen_lab.research.controls import permutations, strata, collision, codes

    f = pd.read_parquet(OPEN / "football.parquet").iloc[:800]
    g = strata(f, "football")
    idx = np.arange(len(f))
    for perm in permutations(g, n=3):
        assert np.array_equal(g[perm], g)
        assert np.array_equal(np.sort(perm), idx)
        assert not np.array_equal(perm, idx)
    from itertools import combinations

    k = codes(f.ts)
    y = f.y.to_numpy()
    r = (f.y - f.closing).to_numpy()
    result, _ = collision(k, y, r, codes(f.season))
    pairs = [(i, j) for i, j in combinations(idx, 2) if k[i] == k[j]]
    assert len(pairs) == result["pairs"]
    assert result["statistic"] == pytest.approx(
        np.mean([r[i] * r[j] for i, j in pairs])
    )


def test_risk_year_shares_subject_partition():
    d = pd.read_parquet(OPEN / "annual.parquet")
    w = pd.read_parquet(OPEN / "wikidata.parquet")
    assert d.uid.is_unique and not {"death", "dod", "death_year"}.intersection(d)
    assert d.age.between(59, 61).all()
    overlap = d.merge(w[["uid", "fold"]], on="uid", how="left", validate="1:1")
    assert (overlap.fold_x == overlap.fold_y).all()
    assert (d.block == d.event_year).all()
    x, _ = ordinary(d)
    assert np.array_equal(x[:, 1], d.event_year)
    assert (x[:, 1] - x[:, 0] - 1 == d.age).all()


def test_balanced_probability_ties_on_skewed_public_sample():
    d = pd.read_parquet(OPEN / "annual.parquet")
    y = d.y.to_numpy()
    assert metrics(y, np.full(len(d), 0.5))["accuracy"] == 0.5


def test_occupation_predictions_use_only_public_demography():
    d = pd.read_parquet(OPEN / "occupation.parquet")
    fields, _ = ordinary(d)
    same, _ = ordinary(d.drop(columns=["role", "y", "fold", "uid"]))
    assert np.array_equal(fields, same)
    assert d.date.mod(10000).ne(101).all()
    assert d.role.eq(0).eq(d.y).all()
    o = pd.read_parquet(OPEN / "offsets/occupation.parquet")
    assert d.uid.equals(o.uid)
    probs = o.filter(regex="^role_").to_numpy()
    assert probs.shape == (len(d), 10)
    assert (probs > 0).all() and np.allclose(probs.sum(axis=1), 1)
