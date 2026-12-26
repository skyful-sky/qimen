"""純數值置換、真實發現資料的時間線與預測欄位防護。"""

import numpy as np
import pytest

from qimen_lab.expansion import evaluation as ev
from qimen_lab.expansion.baseline import controls, whitelist
from qimen_lab.expansion.execution import pack, read, write_once
from qimen_lab.expansion.matrix import clock, dates, shifted, take
from qimen_lab.expansion.outcomes import STATIC
from qimen_lab.expansion.partition import DIR, active, discovery, indices, inner
from qimen_lab.expansion.protocol import LEDGER, count, entries, mask, registered, total
from qimen_lab.ledger import read_events
from qimen_lab.research.controls import permutations
from qimen_lab.research.evaluation import pvalue


def test_reserve_absent_analyses_and_log_all():
    keys = {
        r["exp_id"]
        for r in read_events(LEDGER)
        if r["event"] == "register" and r["track"] == "G45-Eval"
    }
    reg = registered()
    assert {e[0] for e in entries()} == keys and len(keys) == 1167
    assert total() == 18441 and len(active()) == 30
    assert sum(count(reg[k]) for k in active()) == 16578
    for name, spec in reg.items():
        assert mask(name, "standard").sum() == (260 if name in STATIC else 600)
        assert len(spec["candidates"]) <= 5
        assert len(spec["predictions"]) == len(set(spec["predictions"]))
        for k in spec["candidates"][1:]:
            assert not (mask(name, k) & ~mask(name, "standard")).any()
            assert 0 < mask(name, k).sum() < mask(name, "standard").sum()


def test_true_clock_and_raw_serialization(tmp_path):
    assert clock().shape[:3] == (5760, 2, 12) and len(dates()) == 5760
    p = tmp_path / "audit.zst"
    write_once(p, pack({"v": np.eye(2)}))
    assert np.array_equal(read(p)["v"], np.eye(2))
    with pytest.raises(FileExistsError):
        write_once(p, b"")


def test_exact_sky_lookup_and_paired_exchange(monkeypatch):
    # 使用純數值矩陣檢查索引與四則運算，無結果標籤。
    g = np.array([1, 0, 1, 0, 0, 3, 2, 2])
    z = np.arange(8.0)[:, None]
    x = np.cos(z)
    w = np.sin(z[:, 0])
    ix = np.stack(list(permutations(g, 101, 42)))
    monkeypatch.setattr(ev, "tree_from_string", lambda k: k)
    monkeypatch.setattr(ev, "tree_delta", lambda k, a, b: a[:, 0] * b[:, 0] + k)
    got = ev.sky_placebo(w, [(np.arange(5), 1), (np.arange(5, 8), 2)], z, x, g, ix)

    def score(k):
        return w @ (z[:, 0] * x[k, 0] + 1 + (g > 1))

    actual = score(np.arange(8))
    draws = np.array([score(k) for k in ix])
    assert np.allclose(got[:2], (pvalue(draws, actual), actual))
    assert np.allclose(got[2], np.quantile(draws, ev.QUANTILES))
    a = np.column_stack((w, z, x))
    p, stat, ci = ev.swap_test(a, 102)
    random = np.random.default_rng(ev.SEED).integers(2, size=(102, len(g)))
    brute = (1 - 2 * random) @ a
    assert np.allclose(p, pvalue(brute, stat))
    assert np.allclose(ci, np.quantile(brute, ev.QUANTILES, axis=0))
    bad = ix.copy()
    bad[:, 0], bad[:, 6] = ix[:, 6], ix[:, 0]
    with pytest.raises(PermissionError):
        ev.sky_placebo(w, [(np.arange(8), 1)], z, x, g, bad)


@pytest.mark.skipif(not DIR.is_dir(), reason="需重建 Wikidata 發現區")
def test_expansion_no_future_or_identifier_features():
    seen = {}
    for task in active():
        d = discovery(task)
        for tr, te in indices(d):
            assert len(list(inner(d, tr))) == 3
            assert d.iloc[tr].block.max() < d.iloc[te].block.min()
        for k, fold in zip(d.uid, d.fold, strict=True):
            assert seen.setdefault(k, fold) == fold
    for task in ("degree_high", "when_marriage"):
        d = discovery(task).iloc[:12]
        v = whitelist(d)
        assert not ({"uid", "y", "block", "band", "fold"} & set(v))
        assert np.array_equal(controls(v).ordinary, controls(d).ordinary)
        a, b = take(task, d), take(task, v)
        assert np.array_equal(a.design.x, b.design.x) and np.array_equal(a.sky, b.sky)
        u = shifted(d)
        assert (v.date != u.date).all() and (
            (v.date // 10000) == (u.date // 10000)
        ).all()
        assert (
            ((v.date // 100 % 100 - 1) // 3) == ((u.date // 100 % 100 - 1) // 3)
        ).all()
        assert v.drop(columns=["date"]).equals(u.drop(columns=["date"]))
        with pytest.raises(PermissionError):
            controls(v.assign(age=v.age + 1))
