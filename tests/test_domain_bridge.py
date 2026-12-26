"""非競賽問句的條件目標、拒絕條件和無標籤的機率恆等式。"""

import json

import numpy as np
import pytest
from scipy.special import softmax
from test_stem_coverage import cases

from qimen_lab.bridge import prepare
from qimen_lab.data.common import ROOT
from qimen_lab.expansion.matrix import dates
from qimen_lab.expansion.transfer import LIFE
from qimen_lab.natal.moments import asdate
from qimen_lab.terminal import PLAN
from qimen_lab.terminal.options import options_only
from qimen_lab.terminal.projection import events, probabilities
from qimen_lab.terminal.transfer import M, S, subject


def reference():
    day = next(v for v in dates() if v // 10000 == 1970)
    return subject(dict(datetime=asdate(day).isoformat(), gender=""))


def audit():
    by = {}
    c = reference()
    for kind, stem, opts, expected in cases():
        row = by.setdefault(kind, dict(n=0, parsed=0, matched=0, without=0))
        q = options_only(opts, stem=stem)
        row["n"] += 1
        row["parsed"] += int(q.complete and q.semantic.statements == expected)
        row["matched"] += int(events(q, c)[0] is not None)
        old = options_only(opts)
        row["without"] += int(
            old.semantic.statements == expected and events(old, c)[0] is not None
        )
    total = {k: sum(r[k] for r in by.values()) for k in next(iter(by.values()))}
    return dict(
        scope="非競賽題幹依賴模板。資格以 1970 年首個抽樣日格為準，不生成任何結局。",
        templates=by,
        total=total,
    )


def test_projection_coverage_templates():
    r = audit()
    assert r["total"]["parsed"] == r["total"]["n"] == 196
    assert 0 < r["total"]["matched"] < r["total"]["n"] and r["total"]["without"] == 0
    path = ROOT / "reports/expansion/transfer_templates.json"
    if path.exists():
        assert json.loads(path.read_bytes()) == r


def test_conditional_likelihood_normalization():
    c = reference()
    q = options_only(["2016年", "2018年"], stem="哪一年結婚")
    m, why = events(q, c)
    assert why == "完整投影"
    # 只用數學機率，沒有個案結果。
    v = np.linspace(0.05, 0.95, M * S).reshape(M, S, 1)
    w = np.full_like(v, 0.3)
    ref = {("s", "when_marriage", 2016): v, ("s", "when_marriage", 2018): w}
    ans = probabilities("s", q.semantic.surface, m, ref)
    i = PLAN["models"].index(LIFE[0])
    np.testing.assert_allclose(
        ans[i, :, 0],
        (v[i] * (1 - w[i]) / (v[i] * (1 - w[i]) + w[i] * (1 - v[i])))[:, 0],
    )
    q = options_only(["學士", "碩士", "博士"], stem="最高學歷")
    m, _ = events(q, c)
    p = probabilities(
        "s",
        q.semantic.surface,
        m,
        {("s", "degree_high", 0): v, ("s", "degree_doctor", 0): w},
    )
    np.testing.assert_allclose(
        p[i], np.column_stack([1 - v[i], v[i] * (1 - w[i]), v[i] * w[i]])
    )
    q = options_only(["離婚", "畢業"], stem="2019年發生何事")
    m, _ = events(q, c)
    p = probabilities(
        "s",
        q.semantic.surface,
        m,
        {("s", "which_divorce", 2019): v, ("s", "which_graduate", 2019): w},
    )
    np.testing.assert_allclose(
        p[i],
        softmax(np.log(np.column_stack([v[i], w[i]])) + q.semantic.surface, axis=1),
    )
    assert np.allclose(p[2], 0.5)


@pytest.mark.parametrize(
    "stem,opts",
    [
        ("哪一年結婚", ["2014年", "2016年"]),
        ("哪一年結婚", ["2015年", "2015年"]),
        ("哪一年沒有結婚", ["2015年", "2017年"]),
        ("哪一年離婚", ["2015年至2016年", "2017年"]),
        ("哪一年患病", ["2015年", "2017年"]),
        ("哪一年跨國遷居", ["2015年", "2017年"]),
        ("哪一年婚禮", ["2015年", "2017年"]),
        ("哪一年結婚", ["1980年", "1981年"]),
        ("哪一年結婚", ["2025年", "2026年"]),
        ("哪一年結婚", ["2016年離婚", "2018年"]),
        ("2019年", ["住院", "上任"]),
        ("2019年", ["獲利", "淨資產上升"]),
        ("2019年", ["升職", "上任"]),
        ("2019年", ["上任", "上任"]),
        ("2019年", ["受傷", "意外死亡"]),
        ("2019年", ["定罪", "入獄"]),
        ("2019年", ["就任", "手術"]),
        ("2019年", ["大學畢業", "生病"]),
        ("2019年", ["生女", "生病"]),
        ("2019年", ["死於癌症", "死於腦中風"]),
        ("2019年", ["移民", "跨國遷居"]),
        ("", ["已婚", "未婚"]),
        ("", ["子女一名", "沒有子女"]),
        ("", ["死亡", "有子女"]),
    ],
)
def test_distinct_endpoints_cannot_substitute(stem, opts):
    assert events(options_only(opts, stem=stem), reference())[0] is None


def test_eras_and_chart_tokens_block_before_parse():
    for word in (
        "乾造",
        "坤造",
        "命造",
        "偏財",
        "正官",
        "日元",
        "流月",
        "天乙",
        "值符",
        "官殺",
        "比劫",
        "身強",
        "夫妻宫",
        "遷移宮",
        "子午沖",
        "乙年",
        "1991年生，",
        "1990/09",
        "西經",
        "Answer: A",
        "參考答案",
    ):
        assert prepare(["2016", "2018"], stem=word + "哪一年結婚").blocked
        assert prepare([word + "2016", "2018"], stem="哪一年結婚").blocked
    assert not prepare(["2016年生子", "2018年生子"]).blocked
    assert not prepare(["2016年生病", "2018年生病"]).blocked
    assert events(options_only(["2016年", "2018年"], stem="哪年生子"), None)[0] is None


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
