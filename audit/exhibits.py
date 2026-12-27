"""以公開彙總核算白皮書每張表格。沒有保留資料讀取或重評入口。"""

import argparse
import re

import pandas as pd

from .results import ROOT, SUPP, check, read, unpack
from .tables import (
    DYNAMIC,
    FOLDER,
    LABEL,
    NATAL,
    PANELS,
    fmt,
    pct,
    series,
    table,
    verdict,
)

PAPER = ROOT / "reports/FINAL_EMPIRICAL_WHITE_PAPER.md"


def summary_tables(data, extra):
    out = {}
    nulls = []
    coverage = []
    scores = []
    rand = []
    for k, label in PANELS.items():
        p = data["panel", k]
        c = p["coverage"]
        b = p["baseline"]
        s = p["models"]["T0-Rand"]
        subsets = extra["subsets"][k]
        routes = [
            v for method, v in p["models"].items() if not method.startswith("T0-")
        ]
        check(
            len(routes) == len(subsets["specific"]) == 73 and p["permutations"] == 1000,
            "競賽分區路線或負控制數不符",
        )
        check(
            all(
                v["identical"]
                and v["changed"] == v["choice_changed"] == 0
                and v["raw"] == b["raw"]
                and v["mcnemar"]["wins"] == v["mcnemar"]["losses"] == 0
                and v["mcnemar"]["p"] == 1
                and v["bootstrap"]["bss"] == v["bootstrap"]["delta_ll"] == [0, 0]
                and max(abs(x) for x in v["null_bss"] + v["null_delta_ll"]) < 1e-12
                and v["perm_ll"] == v["perm_bss"] == v["perm_p"] == 1
                for v in routes
            ),
            "競賽負控制不一致",
        )
        check(
            all(
                t == {"n": 0, "subjects": 0}
                for t in [
                    subsets["mapped"],
                    subsets["any_changed"],
                    *subsets["specific"].values(),
                ]
            ),
            "子集非空",
        )
        nulls.append(
            [
                label,
                b["n"],
                len(routes),
                fmt(routes[0]["bss"]),
                fmt(routes[0]["delta_ll"]),
                "0 至 0",
                fmt(routes[0]["perm_bss"]),
                fmt(routes[0]["perm_ll"]),
                subsets["mapped"]["n"],
                subsets["any_changed"]["n"],
                "無法估計",
            ]
        )
        coverage.append(
            [
                label,
                c["subjects"],
                b["n"],
                c["parsed"],
                *[
                    c["reasons"].get(key, 0)
                    for key in [
                        "隔離",
                        "至少一項未辨識",
                        "內容不完整或涉及親屬",
                        "無對應結果模型",
                    ]
                ],
                c["mapped"],
                c["any_changed"],
                c["any_choice_changed"],
            ]
        )
        scores.append(
            [
                label,
                b["raw"],
                pct(b["accuracy"]),
                " 至 ".join(pct(x) for x in b["bootstrap"]["accuracy"]),
                fmt(b["logloss"]),
                fmt(b["brier"]),
                fmt(b["ece"], 4),
                pct(p["random"]),
            ]
        )
        rand.append(
            [
                label,
                p["choices"]["4"],
                p["choices"]["5"],
                s["raw"],
                fmt(s["logloss"]),
                fmt(s["brier"]),
                fmt(s["bss"], 6),
                fmt(s["delta_ll"], 6),
                s["mcnemar"]["wins"],
                s["mcnemar"]["losses"],
                fmt(s["holm"]),
            ]
        )
    out["nulls"] = table(
        [
            "分區",
            "全題",
            "路線",
            "BSS",
            "ΔLL",
            "移日兩增益中央 95%",
            "BSS 尾率",
            "ΔLL 尾率",
            "映射題",
            "改變題",
            "兩子集得分及尾率",
        ],
        nulls,
    )
    out["coverage"] = table(
        [
            "分區",
            "人",
            "題",
            "解析",
            "隔離",
            "缺項",
            "不完整或親屬",
            "無模型",
            "映射",
            "機率變",
            "首選變",
        ],
        coverage,
    )
    out["scores"] = table(
        [
            "分區",
            "命中",
            "命中率",
            "人群集 95% 區間",
            "LL",
            "Brier",
            "ECE",
            "均猜期望率",
        ],
        scores,
    )
    out["rand"] = table(
        [
            "分區",
            "四選",
            "五選",
            "均勻命中",
            "LL",
            "Brier",
            "BSS",
            "ΔLL",
            "贏",
            "輸",
            "Holm",
        ],
        rand,
    )
    editions = []
    pooled = data["panel", "pooled"]
    for v in read("reports/contest_audit.json")["editions"]:
        year = v["year"]
        if str(year) not in pooled["by_year"]:
            continue
        z = pooled["by_year"][str(year)]
        raw = str(z["raw"][0]) + "/" + str(z["n"])
        trimmed = str(z["trimmed"][0]) + "/30" if z["trimmed"] else "—"
        denom = 30 if z["trimmed"] else z["n"]
        champions = [
            f"{r['score']}/{denom}"
            for r in v["champions"]
            if r["rank"] == "冠軍" and r["out_of"] == denom and z["complete"]
        ]
        editions.append(
            [
                year,
                "是" if z["complete"] else "否",
                v["gold"],
                v["silver"],
                raw,
                fmt(z["expected"], 2),
                trimmed,
                fmt(z["trim_expected"], 2),
                "、".join(champions) or "—",
            ]
        )
    out["editions"] = table(
        [
            "年",
            "完整",
            "金",
            "銀",
            "原始",
            "均猜原始期望",
            "去極值",
            "均猜去極期望",
            "同期冠軍參考",
        ],
        editions,
    )
    out["master"] = table(
        ["原出題師門", "可評命主", "可評題", "命中", "均猜期望率"],
        [
            [k, v["subjects"], v["n"], v["raw"][0], pct(v["random"])]
            for k, v in pooled["school2018"].items()
        ],
    )
    ext = []
    directions = []
    selective = []
    for kind, k, block in series(data):
        if kind == "panel":
            continue
        b = block["baseline"]
        stack = block["models"]["R4-Stack"]
        ext.append(
            [
                LABEL[k],
                f"{b['n']:,}",
                round(b["rate"] * b["n"]),
                fmt(b["logloss"]),
                fmt(b["brier"]),
                fmt(b["ece"], 4),
                fmt(stack["logloss"]),
                fmt(stack["brier"]),
                fmt(stack["bss"]),
                fmt(stack["holm"], 4),
                fmt(stack["perm_p"], 4),
                verdict(stack),
            ]
        )
        if kind == "source" or k in (
            "divorced",
            "degree_doctor",
            "when_marriage",
            "which_enrolment",
            "medical_record",
        ):
            z = extra["directions"][k]["All"]
            directions.append(
                [
                    LABEL[k],
                    f"{round(z['n'] * z['both']):,}/{z['n']:,}",
                    pct(z["net_coverage"]),
                    pct(z["net_accuracy"]),
                    pct(z["posthoc"]),
                    pct(z["reversed"]),
                    pct(b["accuracy"]),
                    fmt(stack["bss"]),
                ]
            )
        if kind == "source":
            s = block["selective"]
            a = s["strong"]
            c = s["grid"][0]
            selective.append(
                [
                    LABEL[k],
                    pct(c["coverage"]),
                    pct(c.get("accuracy")),
                    fmt(c.get("bss")),
                    pct(a["coverage"]),
                    pct(a.get("accuracy")),
                    pct(a.get("baseline_accuracy")),
                    fmt(a.get("bss")),
                ]
            )
    headers = [
        "任務",
        "列",
        "正類",
        "T0 LL",
        "T0 Brier",
        "T0 ECE",
        "堆疊 LL",
        "堆疊 Brier",
        "BSS",
        "Holm",
        "置換",
        "判定",
    ]
    out["original"] = table(headers, ext[:9])
    out["status"] = table(headers, ext[9:17])
    out["timing"] = table(headers, ext[17:27])
    out["dated"] = table(headers, ext[27:])
    out["posthoc"] = table(
        [
            "任務",
            "雙向／全部",
            "淨票覆蓋",
            "淨票命中",
            "可解釋",
            "反轉可解釋",
            "T0 全體命中",
            "堆疊 BSS",
        ],
        directions,
    )
    out["selective"] = table(
        [
            "任務",
            "排名覆蓋",
            "排名命中",
            "排名 BSS",
            "強判覆蓋",
            "強判命中",
            "同列 T0 命中",
            "強判 BSS",
        ],
        selective,
    )
    return out


def comparison_tables(data, df):
    out = {}
    m = df[df.observed & df.scope.ne("panel")]
    rule = m[m.type == "rules"]
    models = m[m.type == "models"]

    def count(title, q):
        return [
            title,
            len(q),
            int(((q.bss > 0) & (q.delta_ll > 0)).sum()),
            int((q.holm < 0.01).sum()),
            int((q.perm_p < 0.01).sum()),
            int(q["pass"].sum()),
            int(q.equiv_adjusted.sum()),
            int(q.identical.sum()),
            int(q.decision.eq("未定").sum()),
        ]

    header = [
        "分組",
        "項目",
        "兩損失改善",
        "Holm < .01",
        "置換 < .01",
        "通過",
        "等效",
        "同值",
        "未定",
    ]
    out["counts"] = table(
        header,
        [
            count("大賽四分區", df[df.scope == "panel"]),
            count("外部對 T0", models[models.reference == "T0"]),
            count("指定成對對比", models[models.reference != "T0"]),
            count(
                "原命理與動態規則",
                rule[(rule.scope == "source") & rule.family.ne("mined")],
            ),
            count("殘差交互作用", rule[rule.family == "mined"]),
            count("生命事件規則", rule[rule.scope == "life"]),
            count("全部實測", df[df.observed]),
        ],
    )
    groups = []
    for school, x in rule.groupby("school", sort=True):
        groups.append(count(school, x))
    out["rules"] = table(header, groups)

    def group(keys, name, filt=None):
        subset = models[models.id.isin(keys)]
        if filt is not None:
            subset = subset[subset.source.isin(filt)]
        check(len(subset) > 0, "分組為空 " + name)
        return count(name, subset)

    lines = []
    for term, label in [
        ("Ziping", "子平"),
        ("Qiongtong", "調候"),
        ("Mangpai", "盲派賓主"),
        ("Shensha", "神煞"),
        ("Sanhe", "通行三合"),
        ("Strength", "旺弱喜忌"),
        ("Tianji", "天紀"),
        ("Feixing", "飛星"),
        ("Qimen", "奇門"),
        ("Liuren", "大六壬"),
        ("Meihua", "梅花時間"),
        ("Liuyao", "六爻"),
    ]:
        for tag in ["R1", "R2"]:
            lines.append(group([tag + "-" + term], label + " " + tag))
    for ids, name in [
        (["H2H-classic"], "天紀對飛星 R1"),
        (["H2H-Tianji", "H2H-adjusted"], "天紀對飛星 R2"),
        (["INC-Palace"], "全宮對指定宮"),
        (["INC-Power"], "保留旺弱乘積對刪除"),
        (["INC-Flow"], "納入歲運對刪除"),
        (["R2-nested"], "內窗選擇"),
        (["R2-KO"], "替身剪枝"),
        (["R3-sky"], "純星曆週期"),
        (["R4-Stack"], "非負堆疊"),
        (["R4-Gated"], "共識閘"),
    ]:
        lines.append(group(ids, name))
    out["schools"] = table(header, lines)
    dyn = []
    for tag, title in [
        ("R2-standard", "拆補與中氣標準"),
        ("R2-zhirun", "改置閏"),
        ("R2-maoshan", "改茅山"),
        ("R2-yin", "改陰盤"),
        ("R2-jieqi", "大六壬改節換"),
        ("R2-number", "梅花改數字"),
        ("R2-minus24", "時刻提前 24 小時"),
        ("R2-boundary", "邊界積分"),
        ("R2-apparent", "地方真太陽時"),
        ("R2-zi", "子初換日"),
        ("R2-opened", "市場開放時"),
    ]:
        vals = [data["source", k]["models"].get(tag) for k in DYNAMIC]
        actual = [r for r in vals if r is not None]
        check(len(actual) > 0, "未有指定變體")
        dyn.append(
            [
                title,
                *[fmt(r["bss"]) if r is not None else "—" for r in vals],
                sum(r["pass"] for r in actual),
                sum(r["equiv_adjusted"] for r in actual),
                sum(r["identical"] for r in actual),
            ]
        )
    out["dynamic"] = table(
        ["變體", *[LABEL[k] for k in DYNAMIC], "通過", "等效", "同值"], dyn
    )
    env = []
    shift = []
    for k in DYNAMIC:
        a = data["source", k]
        v = a["shift"]
        shift.append(
            [
                LABEL[k],
                pct(v["moved_share"]),
                fmt(v["bss"]),
                " 至 ".join(fmt(x) for x in v["null_bss"][::2]),
                fmt(v["perm_bss"], 4),
                fmt(v["delta_ll"]),
                fmt(v["perm_ll"], 4),
            ]
        )
        for sensor, e in a["exposure"].items():
            for tag, ref in [(f"ENV-{sensor}-T0", "T0"), (f"INC-{sensor}", "R2 標準")]:
                r = a["models"][tag]
                env.append(
                    [
                        LABEL[k],
                        "天氣" if sensor == "weather" else "Kp",
                        ref,
                        e["n"],
                        pct(e["fraction"]),
                        fmt(r["bss"], 6),
                        fmt(r["delta_ll"], 6),
                        fmt(r["holm"], 4),
                        fmt(r["perm_p"], 4),
                        fmt(r["tost_holm"], 4),
                        verdict(r),
                    ]
                )
    out["env"] = table(
        [
            "任務",
            "量測",
            "參照",
            "有效列",
            "覆蓋",
            "BSS",
            "ΔLL",
            "Holm",
            "置換",
            "TOST Holm",
            "判定",
        ],
        env,
    )
    out["shift"] = table(
        ["任務", "移動率", "BSS", "移時 BSS 中央 95%", "BSS 尾率", "ΔLL", "ΔLL 尾率"],
        shift,
    )
    ss = []
    for k in NATAL:
        block = data["source", k]["models"]
        q = rule[(rule.source == k) & rule.family.isin(["SS", "YS"])]
        ss.append(
            [
                LABEL[k],
                len(q),
                int(q.equiv_adjusted.sum()),
                int(q.identical.sum()),
                *[
                    fmt(block[item]["bss"], 6)
                    for item in ["R1-Shensha", "R2-Shensha", "R2-standard", "R2-no-SS"]
                ],
                verdict(block["R2-Shensha"]),
            ]
        )
    out["shensha"] = table(
        [
            "任務",
            "神煞條件",
            "等效",
            "同值",
            "古法 BSS",
            "稀疏 BSS",
            "全組 BSS",
            "刪神煞 BSS",
            "稀疏判定",
        ],
        ss,
    )
    return out


def exhibits():
    data = unpack()
    a = summary_tables(data, read(SUPP))
    b = comparison_tables(data, pd.read_parquet(FOLDER / "family.parquet"))
    return {**a, **b}


def render(text):
    for key, v in exhibits().items():
        pattern = f"<!-- {key} -->" + r".*?" + f"<!-- /{key} -->"
        text, n = re.subn(
            pattern,
            lambda _, k=key, w=v: f"<!-- {k} -->\n\n{w}\n<!-- /{k} -->",
            text,
            flags=re.S,
        )
        check(n == 1, "白皮書表格缺漏或重複 " + key)
    return text


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    s = PAPER.read_text()
    content = render(s)
    if parser.parse_args().check:
        check(s == content, "白皮書表格無法重建")
    else:
        PAPER.write_text(content)
