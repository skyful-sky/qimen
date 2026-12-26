"""只讀已公開的兩段彙總，核算預登記分母與生產選擇。"""

import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests

from qimen_lab.expansion.analysis import PRODUCTION, SECTIONS, SUMMARY
from qimen_lab.expansion.partition import active
from qimen_lab.expansion.protocol import REPORT, registered, total
from qimen_lab.research.custody import read_json


def test_frozen_fold_and_rule_counts():
    s = read_json(SUMMARY)
    check = read_json(REPORT / "independent.json")
    assert (
        s["task_count"] == len(s["tasks"]) == len(active()) == check["receipt"]["tasks"]
    )
    assert set(s["missing"]) | set(s["tasks"]) == set(registered())
    assert set(s["missing"]).isdisjoint(s["tasks"])
    assert s["revision"] == check["receipt"]["revision"]
    assert s["estimable"] + s["reserved"] == total()
    assert sum(x["trials"] for x in s["tasks"].values()) == 144
    assert read_json(PRODUCTION) == {k: v["deploy"] for k, v in s["tasks"].items()}
    q = pd.read_parquet(REPORT / "selection.parquet")
    assert len(q) == 144 * 5 and q.groupby(["task", "outer"]).chosen.sum().eq(1).all()
    assert q.groupby("task").outer.nunique().eq(5).all()


def test_distinguish_identity_equivalence_and_failures():
    s = read_json(SUMMARY)
    m = pd.read_parquet(REPORT / "models.parquet")
    x = pd.read_parquet(REPORT / "rules.parquet")
    for k in SECTIONS:
        tab = m[m.split.eq(k)]
        assert tab[tab.kind == "baseline"].n.sum() == s[k]
        rows = pd.concat(
            [tab[tab.kind != "baseline"], x[x.split.eq(k)]], ignore_index=True
        )
        assert (
            len(rows) == s["estimable"]
            and not rows.duplicated(["task", "method"]).any()
        )
        rows = rows.astype(
            {
                "identical": bool,
                "pass": bool,
                "equiv_adjusted": bool,
                "shift_brier_p": float,
            }
        )
        for source, col, method in [
            ("p", "holm", "holm"),
            ("p", "bh", "fdr_bh"),
            ("tost_p", "tost_holm", "holm"),
        ]:
            padded = np.r_[rows[source], np.ones(s["reserved"])]
            expected = multipletests(padded, method=method)[1][: len(rows)]
            np.testing.assert_allclose(expected, rows[col], rtol=0, atol=1e-13)
        assert not (rows.identical & (rows.equiv_adjusted | rows["pass"])).any()
        np.testing.assert_array_equal(
            rows["pass"],
            (rows.delta_ll > 0)
            & (rows.bss > 0)
            & (rows.holm < 0.01)
            & (rows.bh <= 0.05)
            & (rows.perm_p < 0.01)
            & ~rows.identical,
        )
        np.testing.assert_array_equal(
            rows.equiv_adjusted, (rows.tost_holm < 0.05) & ~rows.identical
        )
        np.testing.assert_allclose(
            rows.perm_p, rows[["cohort_p", "shift_p", "shift_brier_p"]].max(axis=1)
        )
    assert (x[x.frozen_ko_keep].frozen_ko_q <= 0.05).all()
    assert not (x.frozen_ko_keep & x.frozen_equiv).any()
