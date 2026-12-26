"""本檔只產生非競賽語法題。沒有假造個人事蹟、命盤或事件結局。"""

import inspect
import json
from pathlib import Path

from qimen_lab.bridge import prepare
from qimen_lab.option_filter import minimize
from qimen_lab.semantics import Atom, bind_stem
from qimen_lab.terminal.options import options_only

ROOT = Path(__file__).resolve().parents[1]
WORDS = {
    "結婚": "marriage",
    "離婚": "divorce",
    "生子": "birth_child",
    "升學": "education",
    "畢業": "graduate",
    "入學": "enrolment",
    "上任": "position",
    "獲獎": "award",
    "轉職": "job_change",
    "升職": "promotion",
    "虧損": "loss",
    "獲利": "profit",
    "生病": "health",
    "急症": "acute",
    "受傷": "injury",
    "手術": "surgery",
    "移民": "migration",
    "跨國遷居": "country_move",
    "定罪": "conviction",
    "入獄": "legal",
    "意外身故": "fatal_accident",
    "自然身故": "natural_death",
    "買樓": "property",
    "失業": "job_loss",
}
DANGERS = (
    "甲子",
    "甲 子",
    "甲．子",
    "乙丑",
    "癸亥",
    "日支",
    "時柱",
    "丙火",
    "農曆",
    "出生",
    "生時",
    "公曆",
    "命盤",
    "紫微",
    "奇門",
    "六壬",
    "四柱",
    "八字",
    "太陰",
    "大限",
    "化忌",
    "田宅宮",
    "夫妻宮",
    "天機",
    "破軍",
    "子時",
    "辰时",
    "斗數",
    "時辰",
    "命盘",
    "生辰",
    "生於",
    "天盘",
    "1982-01-01",
    "1982年1月2日",
    "１９８２／０３／０４",
    "19820304",
    "1982年2月",
    "一九八一年三月十日",
    "09:12",
    "正解",
    "正確選項",
    "答案",
    "甲\u200b子",
    "<script>",
    "https://example.net",
)


def cases():
    for i, (word, domain) in enumerate(WORDS.items()):
        for y in [2016, 2018, 2019]:
            yield (
                "事件綁年份",
                f"哪一年{word}？",
                [f"A. {y}年", f"B. {y + 1}年"],
                ((Atom(domain, (y, y)),), (Atom(domain, (y + 1, y + 1)),)),
            )
            nxt = list(WORDS)[(i + 1) % len(WORDS)]
            yield (
                "年份綁事件",
                f"{y}年發生何事？",
                [f"A. {word}", f"B. {nxt}"],
                ((Atom(domain, (y, y)),), (Atom(WORDS[nxt], (y, y)),)),
            )
        yield (
            "歲數",
            f"何時{word}？",
            ["24歲", "25歲"],
            (
                (Atom(domain, age_window=(24, 24)),),
                (Atom(domain, age_window=(25, 25)),),
            ),
        )
        yield (
            "否定",
            f"哪一年沒有{word}？",
            ["2016年", "2018年"],
            ((Atom(domain, (2016, 2016), -1),), (Atom(domain, (2018, 2018), -1),)),
        )
    yield (
        "明示區間",
        "哪一年結婚？",
        ["2016年至2017年", "2018年至2019年"],
        ((Atom("marriage", (2016, 2017)),), (Atom("marriage", (2018, 2019)),)),
    )
    yield (
        "明示區間",
        "二選一，2019年曾經歷哪一項？",
        ["手術並且住院", "生子"],
        (
            (Atom("surgery", (2019, 2019)), Atom("health", (2019, 2019))),
            (Atom("birth_child", (2019, 2019)),),
        ),
    )
    yield (
        "明示區間",
        "2019年發生甚麼？",
        ["虧損20萬", "沒有獲利"],
        (
            (Atom("loss", (2019, 2019), magnitude=200000),),
            (Atom("profit", (2019, 2019), -1),),
        ),
    )
    yield (
        "明示區間",
        "哪一年結婚？",
        ["Ａ．２０１６年", "Ｂ、２０１８年"],
        ((Atom("marriage", (2016, 2016)),), (Atom("marriage", (2018, 2018)),)),
    )


def audit():
    buckets = {}
    for kind, stem, opts, expected in cases():
        r = buckets.setdefault(kind, dict(n=0, without=0, with_stem=0, strict=0))
        r["n"] += 1
        q = options_only(opts, stem=stem)
        r["without"] += int(prepare(opts).statements == expected)
        r["with_stem"] += int(q.semantic.statements == expected)
        r["strict"] += int(q.complete and q.semantic.statements == expected)
    danger = sum(
        prepare(["2016年", "2018年"], stem=s + "哪一年結婚").blocked
        + prepare([s, "2018年"], stem="哪一年結婚").blocked
        for s in DANGERS
    )
    return dict(
        scope="非競賽模板。分母為整題全部選項及所有原子欄位均正確。非事件模型覆蓋或命中率。",
        templates=buckets,
        total={
            k: sum(v[k] for v in buckets.values()) for k in next(iter(buckets.values()))
        },
        prohibited=2 * len(DANGERS),
        blocked=danger,
    )


def test_sanitized_stem_and_unknown_options(monkeypatch):
    from qimen_lab import bridge

    assert list(inspect.signature(prepare).parameters) == ["options", "stem"]
    viewed = []

    def inspect_masked(stem, options, statements):
        viewed.append((stem, options))
        return bind_stem(stem, options, statements)

    monkeypatch.setattr(bridge, "bind_stem", inspect_masked)
    projected = prepare(["2016年", "2018年"], stem="姓名張三、女性、香港，哪一年結婚？")
    assert not projected.blocked and projected.statements[1] == (
        Atom("marriage", (2018, 2018)),
    )
    assert len(viewed) == 1 and not any(k in viewed[0][0] for k in "張三女香港")
    assert minimize("英國男性") == minimize("台灣女性") == "····"
    viewed.clear()
    for word in DANGERS:
        assert prepare(["2016年", "2018年"], stem=word + "哪一年結婚").blocked
        assert prepare([word, "2018年"], stem="哪一年結婚").blocked
    assert not viewed
    assert prepare(["其他", "2018年"], stem="哪一年離婚").statements[0] == ()
    for stem, opts in [
        ("哪一年結婚或離婚", ["2016年", "2018年"]),
        ("2019年發生何事", ["2018年生子", "離婚"]),
        ("2019年或2021年發生何事", ["結婚", "離婚"]),
        ("父親哪年去世", ["2016", "2019"]),
        ("2019年沒有發生甚麼", ["定罪", "升職"]),
    ]:
        q = prepare(opts, stem=stem)
        assert q.blocked and q.surface == (0.0, 0.0) and not any(q.statements)


def test_all_grammar_and_danger_cases():
    v = audit()
    assert v["total"]["n"] == v["total"]["with_stem"] == v["total"]["strict"]
    assert v["prohibited"] == v["blocked"]
    target = ROOT / "reports/expansion/stem_coverage.json"
    if target.exists():
        assert json.loads(target.read_bytes()) == v


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
