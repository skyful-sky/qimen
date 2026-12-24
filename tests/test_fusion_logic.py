import numpy as np
import pytest

from qimen_lab.fusion.audit import share
from qimen_lab.fusion.protocol import PLAN
from qimen_lab.fusion.stack import agreement, as_matrix, dual
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.execution import load_oof


def test_quantile_coverage_is_exact_with_real_ties():
    d = with_offsets("quake")
    d = d[d.fold >= 0]
    fold = d.fold.to_numpy()
    c = d.p0.to_numpy()
    for target in PLAN["consensus"]["coverage"]:
        weights = share(c, fold, target)
        assert np.allclose(weights, target)
        for f in range(4):
            assert np.isclose(weights[fold == f].mean(), target)


def test_no_omen_or_fabricated_dual_timestamp():
    d = with_offsets("football")
    v = load_oof("football", d)
    with pytest.raises(ValueError):
        as_matrix(v, ["ENV-kp-R2"])
    with pytest.raises(ValueError):
        dual(None, None, independent=True)
    with pytest.raises(ValueError):
        dual(None, None)
    conf = agreement(v, ["R2-Qimen", "R2-Liuren", "R2-Meihua"])
    assert np.all((conf >= 0) & (conf <= 1))
    assert np.allclose(share(conf, d[d.fold >= 0].fold.to_numpy(), 0.2).mean(), 0.2)
