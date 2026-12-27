"""只在 pytest 暫存目錄拆分真實歷史賽事的報價與結果，檢查兩批次銜接。"""

from __future__ import annotations

import json
import math
from datetime import timedelta

import pytest

from qimen_lab.prospective.board import metrics, render
from qimen_lab.prospective.core import ROOT, canonical, instant, sha, stamp
from qimen_lab.prospective.ledger import BOARD, SEED, Book, load
from qimen_lab.prospective.sources import evaluate
from scripts.prospective_predict_and_score import checked, save


def sample():
    return json.loads((ROOT / "tests/fixtures/prospective/public.json").read_bytes())


def history():
    events = sample()["closed"]["final/2627/E1"]
    return [
        {
            "football": [
                {k: v for k, v in event.items() if k not in ("FTR", "FTHG", "FTAG")}
                for event in events
            ]
        },
        {"final/2627/E1": events},
    ]


def prepare_first():
    t = instant("2026-12-15T12:00:00Z")
    opening, _closing = history()
    new, settled, _ = evaluate(opening, t, [])
    assert len(new["football"]) == 3 and not settled
    return Book().prepare(new, {}, t, {"started": stamp(t)})


def test_results_measured_once_and_chain(tmp_path):
    raw, book = prepare_first()
    assert json.loads(raw.splitlines()[0])["prev"] == SEED
    before = metrics(book, "football")
    assert before["issued"] == before["pending"] == 3 and "bss" not in before
    save(tmp_path, raw, book)
    assert checked(tmp_path, {}) == book
    with pytest.raises(FileExistsError):
        save(tmp_path, raw, book)
    assert checked(tmp_path, {}) == book
    t = instant("2026-12-27T09:00:00Z")
    close = history()[1]
    assert not evaluate(close, instant(book.issued), book.pending())[1]
    new, resolved, _ = evaluate(close, t, book.pending())
    assert len(resolved) == 3 and sum(r["y"] for r in resolved.values()) == 1
    raw2, second = book.prepare(new, resolved, t, {"started": stamp(t)})
    assert json.loads(raw2.splitlines()[0])["prev"] == book.tip
    assert book.pending() and not second.pending()
    assert len(second.batches) == 2
    assert not second.prepare({}, {}, t + timedelta(days=1), {"started": stamp(t)})
    save(tmp_path, raw2, second)
    assert checked(tmp_path, {"first_batch": book.batches[0]}) == second
    mu = metrics(second, "football")
    assert mu["pending"] == mu["strong"] == mu["void"] == 0 and mu["scored"] == 3
    assert mu["bss"] == 0 and mu["brier0"] == mu["brier"]
    brier = ll = 0
    for r in close["final/2627/E1"]:
        inv = [1 / float(r[k]) for k in ("AvgH", "AvgD", "AvgA")]
        p = inv[0] / sum(inv)
        y = int(r["FTR"] == "H")
        brier += (p - y) ** 2 / 3
        ll -= math.log(p if y else 1 - p) / 3
    assert mu["brier"] == pytest.approx(brier, abs=1e-12)
    assert mu["logloss"] == pytest.approx(ll, abs=1e-12)
    assert all(
        r["forecast_sha256"] == book.forecasts[k]["sha256"]
        for k, r in second.results.items()
    )
    assert render(second) == (tmp_path / BOARD).read_text()
    with pytest.raises(ValueError, match="已結算"):
        second.prepare({}, resolved, t + timedelta(days=1), {"started": stamp(t)})
    (tmp_path / BOARD).write_text(render(book))
    with pytest.raises(ValueError, match="榜單"):
        checked(tmp_path, {})
    (tmp_path / "prospective" / book.batches[0]["name"]).unlink()
    with pytest.raises(ValueError, match="中斷"):
        load(tmp_path, {})


def test_replay_not_filled_from_lower_ranked_contracts():
    d = sample()
    now = instant(d["as_of"])
    eligible, _, _ = evaluate(d["open"], now, [])
    assert len(eligible["polymarket"]) > 12
    raw, b = Book().prepare(eligible, {}, now, {"started": stamp(now)})
    assert (
        b.batches[0]["new"] == 13
        and b.batches[0]["sha256"] == sha(raw)
        and len(b.parents) == 12
    )
    assert not b.prepare(
        eligible, {}, now + timedelta(seconds=1), {"started": stamp(now)}
    )
    assert all(r["abstain"] and r["p"] == r["p0"] for r in b.forecasts.values())


def test_damaged_or_rewritten_records(tmp_path):
    raw, book = prepare_first()
    first = book.batches[0]
    for bad in [
        raw[:-1],
        raw.replace(b'"T0"', b'"R1"'),
        raw + raw,
        raw.replace(b'"prev"', b' "prev"'),
    ]:
        with pytest.raises(ValueError):
            Book().accept(bad, first["name"])
    lines = raw.splitlines(keepends=True)
    bad = json.loads(lines[-1])
    bad.pop("sha256")
    bad["abstain"] = False
    lines[-1] = canonical(dict(bad, sha256=sha(canonical(bad)))) + b"\n"
    with pytest.raises(ValueError, match="路線"):
        Book().accept(b"".join(lines), first["name"])
    with pytest.raises(ValueError, match="首次存證"):
        load(tmp_path, {"first_batch": first})


def test_no_early_scoring_on_late_publication():
    _, book = prepare_first()
    earlier = instant("2026-12-18T00:00:00Z")
    due = instant("2026-12-29T00:00:00Z")
    outputs = evaluate(history()[1], due, book.pending())[1]
    with pytest.raises(ValueError, match="未到"):
        book.prepare({}, outputs, earlier, {"started": stamp(earlier)})
