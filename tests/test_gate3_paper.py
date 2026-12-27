"""只使用已發布的摘要及推論索引，核對終期報告的分母、表格及連結。"""

import csv
import re
from collections import Counter
from xml.etree import ElementTree

import pandas as pd

from audit.exhibits import PAPER, render
from audit.results import RECEIPT, ROOT, SUPP, digest, read
from audit.tables import FOLDER, LABEL, PANELS


def test_public_paper():
    body = PAPER.read_text()
    assert len(re.findall(r"<!-- /[a-z]+ -->", body)) == 19
    assert render(body) == body
    gate = read("state/PROJECT_STATE.json")["gates"]["G3"]
    assert gate["white_paper_sha256"] == digest("reports/" + PAPER.name)
    assert gate["receipt_sha256"] == digest(RECEIPT)
    for key in (
        "frozen_sha256",
        "receipt_sha256",
        "prediction_sha256",
        "supplement_sha256",
    ):
        assert gate[key] in body
    for name, sha in gate["exhibits_sha256"].items():
        assert digest("reports/terminal/" + name) == sha
    for doc in [PAPER, ROOT / "README.md", *FOLDER.glob("*.md")]:
        for ref in re.findall(r"\]\(([^)]+)\)", doc.read_text()):
            if ref.startswith(("https://", "#")):
                continue
            p = (doc.parent / ref.split("#")[0]).resolve()
            assert p.is_relative_to(ROOT) and p.exists(), p


def test_full_index_includes_the_unmeasured():
    df = pd.read_parquet(FOLDER / "family.parquet")
    assert not df.duplicated(["scope", "source", "type", "id"]).any()
    assert df.decision.value_counts().to_dict() == {
        "等效": 10955,
        "同值": 2410,
        "未定": 9644,
        "缺額": 1863,
    }
    missing = df[~df.observed]
    assert len(df) == 24872 and sorted(missing.groupby("source").size()) == [621] * 3
    assert missing.bss.isna().all() and (missing.p == 1).all()
    measured = df[df.observed]
    assert not measured["pass"].any()
    assert (measured.holm < 0.01).sum() == 79 and (measured.perm_p < 0.01).sum() == 56
    assert not ((measured.holm < 0.01) & (measured.perm_p < 0.01)).any()
    assert (measured.decision.eq("等效") == (measured.tost_holm < 0.05)).all()
    assert len(measured[measured.school == "神煞"]) == 405
    stack = measured[measured.id.eq("R4-Stack") & measured.scope.ne("panel")]
    assert len(stack) == 39 and stack.n.sum() == 75612
    assert stack.decision.value_counts().to_dict() == {
        "等效": 6,
        "同值": 11,
        "未定": 22,
    }


def test_scope_and_diving_denominators():
    with (FOLDER / "editions.tsv").open() as t:
        rows = list(csv.DictReader(t, delimiter="\t"))
    assert {r["分區"] for r in rows} == set(PANELS)
    q = [r for r in rows if r["分區"] == "pooled" and r["方法"] == "T0-Stat"]
    assert sum(int(r["原始分"]) for r in q) == 142
    assert sum(int(r["原始分母"]) for r in q) == 540
    for row in rows:
        if row["跳水分母"] == "30":
            assert (
                int(row["年份"]) >= 2018
                and row["完整屆"] == "True"
                and row["原始分母"] == "40"
            )
            assert 0 <= int(row["原始分"]) - int(row["跳水分"]) <= 10
        else:
            assert row["跳水分母"] == row["跳水分"] == "—"
    assert Counter(
        r["年份"] for r in rows if r["分區"] == "gold" and r["跳水分母"] == "30"
    ) == {"2022": 76, "2023": 76}


def test_both_directions_and_out_of_sample_curves():
    evidence = read(SUPP)["directions"]
    assert len(evidence) == 39
    assert sum(v["All"]["both"] == 1 for v in evidence.values()) == 35
    assert (
        sum(round(v["All"]["n"] * v["All"]["both"]) for v in evidence.values()) == 73533
    )
    chart = ElementTree.parse(FOLDER / "paired.svg")
    text = set(chart.getroot().itertext())
    assert all(LABEL[k] in text for k in evidence)
    s = (FOLDER / "selective.md").read_text()
    assert s.count("| 強判 |") == s.count("| 棄權 |") == 39
    for i in range(2, 11):
        assert s.count(f"| 前 {10 * i}% |") == 39
