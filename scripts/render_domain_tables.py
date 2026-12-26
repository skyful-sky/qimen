"""公開彙總的繁體中文索引。不得在此調整研究或分類規約。"""

from __future__ import annotations

import argparse

import pandas as pd

from qimen_lab.expansion.analysis import SUMMARY
from qimen_lab.expansion.outcomes import TASKS, TIMED
from qimen_lab.expansion.protocol import REPORT
from qimen_lab.research.custody import read_json
from qimen_lab.vault import ensure

TERMS = dict(
    zip(
        TIMED,
        [
            "結婚",
            "離婚",
            "子女出生",
            "入學",
            "畢業",
            "就任",
            "獲獎",
            "病況起始",
            "定罪",
            "跨國遷居",
            "事故死亡",
            "心梗或中風死亡",
        ],
        strict=True,
    )
)
STATUS = {
    "spouse": "曾婚記錄",
    "divorced": "離婚或死亡結束",
    "parent": "有無子女",
    "degree_high": "碩博或學士",
    "degree_doctor": "博士或碩士",
    "medical_record": "醫療或定罪欄目",
    "accidental": "事故或自然死因",
    "acute_cause": "心梗中風或指定癌症",
    "wealth_up": "美元淨資產增長",
}


def label(k):
    if k in STATUS:
        return STATUS[k]
    sub, key = k.split("_", 1)
    return ("年份·" if sub == "when" else "類別·") + TERMS[key]


def v(x):
    if pd.isna(x):
        return "—"
    return f"{x:.3g}" if 0 < abs(x) < 0.000005 else f"{x:.5f}"


def delta(x):
    return "—" if pd.isna(x) else f"{x:+.6f}" if abs(x) >= 0.0000005 else "0.000000"


def table(out, header, rows):
    out.extend(
        ["| " + " | ".join(header) + " |", "|---|" + "---:|" * (len(header) - 1)]
    )
    for row in rows:
        ensure(len(row) == len(header), "表格欄數不符")
        out.append("| " + " | ".join(map(str, row)) + " |")
    out.append("")


def render():
    summary = read_json(SUMMARY)
    src = pd.read_parquet(REPORT / "models.parquet")
    rule = pd.read_parquet(REPORT / "rules.parquet")
    cm = pd.read_parquet(REPORT / "consensus.parquet")
    active = [k for k in TASKS if k in summary["tasks"]]
    out = [
        "# 第 4.5 階段逐任務核算表",
        "",
        "[回到研究報告](../stage4_5_domain_and_stem_bridge.md) · [全部模型與配對](models.parquet) · [逐規則](rules.parquet) · [共識曲線](consensus.parquet) · [三內窗選擇](selection.parquet)",
        "",
        "年份是已知五年段內的指定年命中，類別是已知年份下的所選記錄種類。兩者共用部分人員。各任務分列，請勿加總為人數。類別稀少時，整體命中率與低校準誤差可能同時掩蓋正例漏判。破折號表示無法估計。小於半個末位的增益顯示為零，原始精度見表檔。",
        "",
    ]
    for sec, part in [("oof", "折外"), ("oot", "時外")]:
        d = src[src.split.eq(sec)]
        rows = []
        contrasts = []
        choices = []
        for n in active:
            data = d[d.task.eq(n)].set_index("method")
            base = data.loc["T0"]
            stack = data.loc["R4-Stack"]
            detail = summary["tasks"][n]
            rows.append(
                [
                    label(n),
                    int(base.n),
                    round(base.rate * base.n),
                    detail[sec]["movable"],
                    v(base.logloss),
                    v(base.brier),
                    v(base.auroc),
                    v(base.ece),
                    v(stack.logloss),
                    v(stack.brier),
                    delta(stack.bss),
                    v(stack.holm),
                    v(stack.perm_p),
                ]
            )
            contrasts.append(
                [label(n)]
                + [
                    delta(data.loc[k, "bss"]) if k in data.index else "—"
                    for k in (
                        "R1-Strength",
                        "R1-Tianji",
                        "R1-Feixing",
                        "R2-nested",
                        "R2-KO",
                        "R3-sky",
                        "R4-Stack",
                        "R4-Gated",
                    )
                ]
            )
            choices.append(
                [label(n)]
                + [
                    delta(data.loc[k, "bss"]) if k in data.index else "—"
                    for k in (
                        "H2H-classic",
                        "H2H-adjusted",
                        "INC-Power",
                        "INC-Palace",
                        "INC-Flow",
                    )
                ]
                + [v(detail[sec]["strong"])]
            )
        out.extend(
            [
                f"## {part}的一般基準與非負堆疊",
                "",
                "LL 為平均對數損失，BS 為 Brier，兩者越小越好。正例數由樣本率乘以筆數還原。可移指同層內存在另一人，並不保證其命盤不同。最後兩欄為堆疊相對普通先驗的校正與置換 p。",
                "",
            ]
        )
        table(
            out,
            [
                "任務",
                "列",
                "正例",
                "可移",
                "T0 LL",
                "T0 BS",
                "T0 AUC",
                "T0 ECE",
                "堆疊 LL",
                "堆疊 BS",
                "堆疊 BSS",
                "Holm",
                "置換",
            ],
            rows,
        )
        out.extend(
            [
                f"## {part}各路線相對 T0 的 BSS",
                "",
                "古法三列為固定權重。內選、替身分別為 R2-nested、R2-KO。星曆為 R3-sky。共識為 R4-Gated，衝突列退回 T0。正值代表較低 Brier，不能單憑方向採用。",
                "",
            ]
        )
        table(
            out,
            [
                "任務",
                "古法旺弱",
                "古法天紀",
                "古法飛星",
                "內選",
                "替身",
                "星曆",
                "堆疊",
                "共識",
            ],
            contrasts,
        )
        out.extend(
            [
                f"## {part}的流派與條件消融",
                "",
                "兩個正面對比均以飛星作分母，正值表示天紀的 Brier 較低。消融以刪減版本作分母，正值表示加入該組有利。全宮欄的參照版本只保留目標宮。旺弱只扣掉喜忌乘積，保留主項。無時點任務不估歲運。強判為按較早折外共識門檻實際選取的比例。",
                "",
            ]
        )
        table(
            out,
            ["任務", "純古法", "校正單派", "旺弱乘積", "全宮", "歲運", "強判"],
            choices,
        )
        out.extend(
            [
                f"## {part}逐條檢定",
                "",
                "各族合併展示，單一欄位可在不同任務接受多次檢定。等效指校正雙單尾小於 0.05，完全相同的預測另列。單步係數、作用列數、區間、所有置換 p 與模型篩選結果在逐規則檔。",
                "",
            ]
        )
        grouped = rule[rule.split.eq(sec)].groupby(["school", "family"])
        table(
            out,
            ["派別", "族", "檢定", "觸發非零", "完全相同", "等效", "通過"],
            [
                [
                    a,
                    b,
                    len(t),
                    int((t.coverage_n > 0).sum()),
                    int(t.identical.sum()),
                    int(t.equiv_adjusted.sum()),
                    int(t["pass"].sum()),
                ]
                for (a, b), t in grouped
            ],
        )
        out.extend(
            [
                f"## {part}各覆蓋率的任務中位數",
                "",
                "按共識高低在同窗排序，同分處按比例分配。每個任務一票，僅報分量中位數，不能當作加總後的效益。強判與保留先驗的列按實際門檻分開計算，空集合不納入。",
                "",
            ]
        )
        table(
            out,
            ["選取方式", "任務數", "覆蓋率", "堆疊命中", "T0 命中", "堆疊 BSS"],
            [
                [
                    name,
                    len(u),
                    *[
                        v(u[k].median())
                        for k in ("coverage", "accuracy", "baseline_accuracy", "bss")
                    ],
                ]
                for key, name in [(str(i), f"{20 + i * 10}%") for i in range(9)]
                + [("strong", "強判"), ("abstain", "非強判")]
                for u in [cm[(cm.split == sec) & (cm.subset == key) & (cm.n > 0)]]
            ],
        )
    out.extend(
        [
            "## 五次止損與替身篩選",
            "",
            "外窗欄依時間列出四個內選勝者。全窗欄為以全部發現區重新做三內窗選擇的配置。standard 為標準組，noPower 為去喜忌乘積，area 為保留目標宮，noAids 為去本宮輔助項，noFlow 為去歲運。入選是最終訓練窗的替身篩選數，複驗還須兩段通過。",
            "",
        ]
    )
    table(
        out,
        ["任務", "候選", "未達次數", "四個外窗", "全窗", "入選", "複驗", "生產"],
        [
            [
                label(n),
                a["trials"],
                a["consecutive_misses"],
                "、".join(a["choices"]),
                a["choice"],
                a["selected"],
                len(a["accepted"]),
                a["deploy"],
            ]
            for n in active
            for a in [summary["tasks"][n]]
        ],
    )
    out.extend(["## 欠缺支撐", ""])
    table(
        out,
        ["任務", "原因"],
        [[label(k), "、".join(v)] for k, v in summary["missing"].items()],
    )
    return "\n".join(out)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--check", action="store_true")
    target = REPORT / "audit_tables.md"
    md = render()
    if p.parse_args().check or target.exists():
        ensure(target.read_text() == md, "核算表不同")
    else:
        target.write_text(md)
