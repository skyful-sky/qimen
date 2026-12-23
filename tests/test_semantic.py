"""詞彙結構與機率恆等式。沒有合成命主、命盤標籤或考題正解。"""

import inspect
from pathlib import Path
import json
import pytest

from qimen_lab.semantics import Atom, parse_option, surface_scores
from qimen_lab.bridge import prepare, project, softmax


def test_chart_and_answer_blind():
    assert list(inspect.signature(parse_option).parameters) == ["option"]
    for prohibited in ("正解", "出生", "命盤", "答案", "生辰", "時柱"):
        with pytest.raises(ValueError):
            parse_option(prohibited)
        q = prepare(["學士", prohibited, "博士"])
        assert q.blocked and q.surface == (0.0, 0.0, 0.0)
    for value in [None, {}, 42]:
        with pytest.raises(ValueError):
            parse_option(value)
    assert parse_option("母親過世") == (Atom("relative_death"),)
    assert parse_option("其他未分類") == ()
    assert parse_option("2025年至2020年移居") == ()
    audit = json.loads(Path("reports/baselines/parser.json").read_bytes())
    assert audit["exact"] / audit["total"] >= 0.98


def test_projection_identity_complement_and_deduplication():
    # 任意對稱機率的貝氏因子恆等式，沒有真實結果。
    q = prepare(["A. 移民", "B. 沒有移民"])
    for p in (0.01, 0.25, 0.50, 0.8, 0.99):
        fixed = project(q, lambda atom: ("topic", p, p))
        assert fixed.probabilities == pytest.approx(softmax(q.surface))
        cond = project(q, lambda atom: ("topic", 0.5, p), surface=False)
        assert cond.probabilities == pytest.approx([p, 1 - p])
    dup = prepare(["移民、移居", "移居"])
    assert project(
        dup, lambda atom: ("topic", 0.4, 0.7), surface=False
    ).probabilities == pytest.approx([0.5, 0.5])
    assert not project(
        prepare(["移居、沒有移居", "移居"]), lambda atom: ("topic", 0.4, 0.7)
    ).supported
    assert not project(q, lambda atom: None).supported
    assert project(prepare(["其他", "移居"]), lambda atom: None).reason == "未知語意"
    assert (
        surface_scores(["A. 移民", "B. 移民"])[0]
        == surface_scores(["A. 移民", "B. 移民"])[1]
    )


def test_mask_precedes_parser(monkeypatch):
    from qimen_lab import bridge
    from qimen_lab.option_filter import minimize

    observed = []
    original = bridge.parse_option

    def inspect_tokens(s):
        observed.append(s)
        return original(s)

    monkeypatch.setattr(bridge, "parse_option", inspect_tokens)
    q = prepare(["香港、醫師", "倫敦、律師"])
    assert not q.blocked and len(observed) == 2
    assert observed == ["··、醫師", "··、律師"]
    observed.clear()
    for text in ("1999年3月4日", "正確選項", "生時", "八字", "農曆", "12:30"):
        assert prepare(["護士", text]).blocked
    assert not observed
    assert minimize("1999年升職") == "1999年升職"
