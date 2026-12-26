"""非競賽介面及公開彙總證據。測試沒有存取保留資料的入口。"""

import json
from inspect import signature

import pytest

from qimen_lab import frozen_eval
from qimen_lab.data.common import ROOT
from qimen_lab.expansion.coverage import CHECK, SCHEMA
from qimen_lab.expansion.custody import STATE
from qimen_lab.expansion.execution import output
from qimen_lab.expansion.partition import active
from qimen_lab.expansion.protocol import REPORT, registered, total
from qimen_lab.expansion.transfer import LIFE
from qimen_lab.terminal import PLAN


def test_record_coverage_not_competition():
    d = json.loads(SCHEMA.read_bytes())
    assert d["primary"]["n"] == 51674
    for field in ("mapped", "without", "n", "parsed"):
        assert d["primary"][field] == d["which"][field] + d["status"][field]
    assert d["when"]["n"] == d["which"]["n"] == 22474
    assert d["when"]["n"] - d["when"]["mapped"] == 14
    assert d["status"]["n"] - d["status"]["mapped"] == 1295
    assert d["primary"]["mapped"] == 50379
    if CHECK.exists():
        r = json.loads(CHECK.read_bytes())
        assert r["methods"] == LIFE and r["series"] == 76 and r["positions"] == 9
        assert 0 < r["changes"] <= r["mapped"] < r["n"]
        assert len(r["prediction_sha256"]) == 64


def test_stem_receives_no_context_or_keys(monkeypatch):
    seen = []
    orig = frozen_eval.options_only

    def observe(options, *, stem=None):
        seen.append((tuple(options), stem))
        return orig(options, stem=stem)

    monkeypatch.setattr(frozen_eval, "options_only", observe)
    items, parsed = frozen_eval.parse_rows(
        [
            dict(
                qid="unit",
                subject_id="schema",
                year=None,
                group=0,
                k=2,
                method2018=None,
                question="哪一年結婚",
                options=["2016", "2018"],
            )
        ]
    )
    assert seen == [(("2016", "2018"), "哪一年結婚")]
    assert items[0].sid == "schema" and parsed[0].complete
    assert list(signature(orig).parameters) == ["options", "stem"]
    if json.loads(STATE.read_bytes()).get("unseal_hold"):
        with pytest.raises(PermissionError, match="尚未獲准"):
            frozen_eval.load_evaluator(ROOT, {})
        assert not frozen_eval.PRED.exists() and not frozen_eval.OUTPUT.exists()


def test_model_coverage_receipts():
    path = REPORT / "terminal_checks.json"
    if not path.exists():
        return
    c = json.loads(path.read_bytes())
    assert c["total"] == c["tested"] + c["reserve"] == PLAN["terminal_tests"]
    assert c["reserve"] == 1863 and c["tested"] == 22709
    assert set(c["checks"]) == set(PLAN["sources"]) | set(registered())
    for k in active():
        assert c["checks"][k]["n"] > 0 and len(c["checks"][k]["stamp"]) == 64
        assert output(k, "model").exists()
    assert total() == sum(PLAN["life_tests"].values())
