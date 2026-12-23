"""無人名、命盤與題解的詞組欄位一致性檢查。"""

import json
from pathlib import Path

from qimen_lab.semantics import Atom, parse_option
from qimen_lab.option_filter import minimize

ROOT = Path(__file__).resolve().parents[1]


def audit():
    rows = [
        line.split("\t")
        for line in (ROOT / "configs/option_schema.tsv").read_text().splitlines()
    ]
    tests = []
    for i, (term, domain) in enumerate(rows):
        prefix = ["A. ", "B、", "(C) ", "Ｄ．", "E "][i % 5]
        for phrase, period, polarity in [
            (term, None, 1),
            ("2012年" + term, (2012, 2012), 1),
            ("2020年至2022年" + term, (2020, 2022), 1),
            ("沒有" + term, None, -1),
        ]:
            tests.append((prefix + phrase, (Atom(domain, period, polarity),)))
    extras = [
        ("30歲轉職", (Atom("job_change", age_window=(30, 30)),)),
        ("3名子女", (Atom("birth_child", magnitude=3),)),
        ("虧損20萬", (Atom("loss", magnitude=200000),)),
        ("母親去世", (Atom("relative_death"),)),
        ("未婚", (Atom("marriage", polarity=-1),)),
        (
            "2011年結婚，2014年移居",
            (Atom("marriage", (2011, 2011)), Atom("migration", (2014, 2014))),
        ),
        ("六十歲前身故", (Atom("death_u60", age_window=(0, 59)),)),
        ("住院並且手術", (Atom("health"), Atom("surgery"))),
    ]
    ok = sum(parse_option(s) == atoms for s, atoms in tests)
    complex_ok = sum(parse_option(s) == atoms for s, atoms in extras)
    unknown = ["以上都不對", "乙", "未知類型", "2015年", "尚待確定"]
    blocked = ["出生", "正解", "命盤", "生辰", "籍貫"]
    refused = 0
    for word in blocked:
        try:
            parse_option(word)
        except ValueError:
            refused += 1
    total = len(tests) + len(extras)
    isolated = sum(parse_option(minimize(s)) == atoms for s, atoms in tests + extras)
    return dict(
        isolated_exact=isolated,
        domains=len(set(v for _, v in rows)),
        template_ok=ok,
        template_total=len(tests),
        complex_ok=complex_ok,
        complex_total=len(extras),
        exact=ok + complex_ok,
        total=total,
        valid_rate=(ok + complex_ok) / total,
        unknown_abstentions=sum(not parse_option(s) for s in unknown),
        unknown_total=len(unknown),
        blocked=refused,
        blocked_total=len(blocked),
    )


if __name__ == "__main__":
    result = audit()
    print(result)
    (ROOT / "reports/baselines/parser.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
