"""重建終期索引及附表。只讀正式彙總、已公開登記與規則字典。"""

from __future__ import annotations

import argparse
import io
import json
from itertools import chain

import pandas as pd

from .results import ROOT, SUPP, check, family, pairs, read, unpack, verify

FOLDER = ROOT / "reports/terminal"
PLAN = read("configs/terminal_plan.json")
NATAL = read("configs/natal_trials.json")
DYNAMIC = read("configs/dynamic_trials.json")
DOMAIN = read("configs/domain_trials.json")
ORIGINAL = {
    "wikidata": "Wikidata 未滿六十歲死亡",
    "cura": "CURA 創作與表演",
    "east_asian": "東亞演藝文化",
    "annual": "指定年度本人死亡",
    "occupation": "現代創作與表演",
    "football": "足球主勝",
    "market": "預測市場首項",
    "quake": "地震病例與配對對照",
    "fomc": "FOMC 當日收盤方向",
}
PANELS = {
    "gold": "金組",
    "conservative_gold": "保守金組",
    "silver": "銀組",
    "pooled": "全集",
}
LIFE = {
    "spouse": "曾婚記錄",
    "divorced": "離婚或婚姻因死亡結束",
    "parent": "有無子女",
    "degree_high": "碩博或學士",
    "degree_doctor": "博士或碩士",
    "medical_record": "醫療或定罪欄目",
    "accidental": "事故或自然死因",
    "acute_cause": "心梗中風或指定癌症",
    "wealth_up": "美元淨資產增長",
}
EVENT = {
    "marriage": "結婚",
    "divorce": "離婚",
    "birth_child": "子女出生",
    "enrolment": "入學",
    "graduate": "畢業",
    "position": "就任",
    "award": "獲獎",
    "health": "病況起始",
    "conviction": "定罪",
    "country_move": "跨國遷居",
    "fatal_accident": "事故死亡",
    "acute_fatal": "心梗或中風死亡",
}
for prefix, topic in [("when", "年份"), ("which", "類別")]:
    LIFE.update({prefix + "_" + k: topic + " · " + v for k, v in EVENT.items()})
LABEL = {**ORIGINAL, **LIFE, **PANELS}
check(
    set(LIFE) == set(DOMAIN) and set(ORIGINAL) == set(PLAN["sources"]),
    "標籤清單與原登記不同",
)


def series(data):
    return [
        (kind, k, data[kind, k])
        for kind, keys in (("source", ORIGINAL), ("life", LIFE), ("panel", PANELS))
        for k in keys
        if (kind, k) in data
    ]


def verdict(z):
    if z is None:
        return "缺額"
    if z["identical"]:
        return "同值"
    if z["pass"]:
        return "優勢及等效" if z["equiv_adjusted"] else "優勢"
    return "等效" if z["equiv_adjusted"] else "未定"


def fmt(v, n=5):
    if v is None or pd.isna(v):
        return "—"
    if not v:
        return "0"
    if v == 1:
        return "1"
    return f"{v:.3g}" if abs(v) < 10 ** (-n) else f"{v:.{n}f}"


def pct(v):
    return "—" if v is None else f"{100 * v:.2f}%"


def interval(bounds):
    return "—" if bounds is None else " 至 ".join(fmt(a, 4) for a in bounds)


def table(fields, rows):
    def row(a):
        check(len(a) == len(fields), "附表欄數不同")
        return (
            "| "
            + " | ".join(str(x).replace("|", "｜").replace("\n", " ") for x in a)
            + " |"
        )

    return (
        "\n".join([row(fields), row(["---"] * len(fields)), *(row(r) for r in rows)])
        + "\n"
    )


def metadata():
    lookup = {}
    for scope, keys in (("natal", NATAL), ("dynamic", DYNAMIC), ("domain", DOMAIN)):
        book = read(f"configs/{scope}_rules.json")["rules"]
        for k in keys:
            lookup[k] = {r["rule_id"]: r for r in book}
    for k, items in read("configs/interaction_rules.json").items():
        for z in items["rules"]:
            check(z["rule_id"] not in lookup[k], "條件識別碼重複")
            lookup[k][z["rule_id"]] = {**z, "family": "mined"}
    return lookup


def reserve():
    for k, task in DOMAIN.items():
        if not read("data/discovery/domains/manifest.json")["datasets"][k]["excluded"]:
            continue
        for group, keys in (
            ("models", [*task["predictions"], *task["pairs"]]),
            ("rules", chain.from_iterable(task["units"].values())),
        ):
            for code in keys:
                left, right = task["pairs"].get(code, (code, "T0"))
                yield "life", k, group, code, left, right, None, None


def index(data):
    lookup = metadata()
    rows = []
    keys = (
        "n",
        "raw",
        "rate",
        "accuracy",
        "auroc",
        "ece",
        "logloss",
        "brier",
        "bss",
        "delta_ll",
        "clusters",
        "p",
        "holm",
        "bh",
        "perm_p",
        "perm_bss",
        "perm_ll",
        "cohort_p",
        "shift_p",
        "shift_brier_p",
        "tost_p",
        "tost_holm",
        "identical",
        "pass",
        "equiv_adjusted",
        "coverage_n",
        "changed",
        "choice_changed",
    )
    for kind, k, group, code, left, right, z, base in chain(family(data), reserve()):
        m = lookup[k][code] if group == "rules" else {}
        row = {
            "scope": kind,
            "source": k,
            "task": LABEL[k],
            "type": group,
            "id": code,
            "left": left,
            "reference": right,
            "observed": z is not None,
            "decision": verdict(z),
        }
        for name in ("system", "school", "family", "condition", "source_ref"):
            row[name] = m.get(name)
        if z is None:
            row.update({a: 1.0 for a in ("p", "holm", "bh", "tost_p", "tost_holm")})
        else:
            row.update({name: z.get(name) for name in keys})
            row.update(reference_brier=base["brier"], reference_ll=base["logloss"])
            for key in ["ci90", "ci95"]:
                row[key + "_low"], row[key + "_high"] = z.get(key) or (None, None)
            if group == "models":
                row.update({"mcnemar_" + x: v for x, v in z["mcnemar"].items()})
                for metric in ("accuracy", "bss", "delta_accuracy", "delta_ll"):
                    name = "bootstrap_" + metric
                    row[name + "_low"], row[name + "_high"] = z["bootstrap"][
                        metric
                    ] or (None, None)
        rows.append(row)
    df = (
        pd.DataFrame(rows)
        .sort_values(["scope", "source", "type", "id"])
        .reset_index(drop=True)
    )
    check(
        len(df) == 24872
        and df["observed"].sum() == 23009
        and not df.duplicated(["scope", "source", "type", "id"]).any(),
        "沒有逐項對位全部檢定",
    )
    return df


def model_tables(data):
    lines = [
        "# 終期附表一　各來源全部預測與成對比較",
        "每列依同一任務、同一觀測計算。一般基準為 T0，大賽為 T0-Stat。對比欄為「左法 ÷ 參照」，列出左法的絕對損失，BSS 及 ΔLL 依指定參照計算。大賽為多類別，其餘為二元。區間為 5,000 次成對群集自助的 BSS 百分位 95% 區間。精確 McNemar 採單尾並校正。全部結果及逐條件欄位另見 [統計索引](family.parquet)。",
        "「同值」代表機率在原定容差內與參照相同，單獨列示。「等效」代表 BSS 通過 ±0.002 及全族 Holm 校正的雙單尾檢定。「未定」代表未證明優勢亦未證明等效，包含可能較差的情況。優勢需 BSS 及 ΔLL 皆為正，優勢 Holm 與預定置換尾率均小於 0.01，且 BH q 不大於 0.05。以下均為終期單段判定，不能作為再選模型的依據。欄位顯示有捨入，裁決使用原值。",
    ]
    for kind, k, d in series(data):
        b = d["baseline"]
        lines.append("## " + LABEL[k] + "　" + k)
        if kind == "panel":
            c = d["coverage"]
            lines.append(
                f"共 {b['n']} 題、{c['subjects']} 位命主，解析 {c['parsed']} 題、映射 {c['mapped']} 題。猜中期望 {pct(d['random'])}。最高選項平手使用凍結雜湊。"
            )
        else:
            lines.append(
                f"共 {b['n']:,} 列，正類比例 {pct(b['rate'])}，同層可交換 {d['movable']:,} 列。"
            )
        pair = pairs(kind, k)
        fields = [
            "方法或對比",
            "參照",
            "命中率",
            "LL",
            "Brier",
            "AUC",
            "ECE",
            "ΔLL",
            "BSS",
            "BSS 95%",
            "原 p",
            "Holm",
            "BH q",
            "置換 p",
            "TOST Holm",
            "McNemar Holm",
            "裁決",
        ]
        rows = []

        def values(z):
            return [
                pct(z["accuracy"]),
                fmt(z["logloss"]),
                fmt(z["brier"]),
                fmt(z.get("auroc"), 4),
                fmt(z["ece"], 4),
            ]

        base = "T0-Stat" if kind == "panel" else "T0"
        rows.append([base, "—", *values(b), *(["—"] * 9), "基準"])
        names = PLAN["models"][1:] if kind == "panel" else sorted(d["models"])
        for name in names:
            r = d["models"][name]
            lhs, rhs = pair.get(name, (name, base))
            title = lhs if lhs == name else name + "（" + lhs + "）"
            rows.append(
                [
                    title,
                    rhs,
                    *values(r),
                    fmt(r["delta_ll"]),
                    fmt(r["bss"]),
                    interval(r["bootstrap"]["bss"]),
                    *[fmt(r[q], 4) for q in ("p", "holm", "bh", "perm_p", "tost_holm")],
                    fmt(r["mcnemar"]["holm"], 4),
                    verdict(r),
                ]
            )
        lines.append(table(fields, rows).strip())
    return "\n\n".join(lines) + "\n"


def direction_tables(data, extra):
    lines = [
        "# 終期附表二　事後方向彈性與事前非平手淨票",
        "每一列以同一組終期觀測計算，同向與反向均允許任取條件。「雙向」要求同一列能同時提出兩種說法。事前只用固定正負極性之和。未指定極性及平手不能作為有方向預測。與基本率和一般統計機率的正式對比見[附表一](models.md)。",
    ]
    for kind, k, v in series(data):
        if kind == "panel":
            continue
        lines.append("## " + LABEL[k])
        rows = []
        for name, d in extra["directions"][k].items():
            rows.append(
                [
                    name,
                    d["n"],
                    round(d["both"] * d["n"]),
                    *[
                        pct(d[field])
                        for field in (
                            "both",
                            "unique",
                            "posthoc",
                            "reversed",
                            "net_coverage",
                            "net_accuracy",
                        )
                    ],
                ]
            )
        lines.append(
            table(
                [
                    "學派",
                    "觀測",
                    "雙向列",
                    "雙向",
                    "僅一向",
                    "能解釋",
                    "反轉亦可",
                    "非平手",
                    "非平手命中",
                ],
                rows,
            ).strip()
        )
    return "\n\n".join(lines) + "\n"


def contest(data):
    out = []
    for name in PANELS:
        a = data["panel", name]
        for year, r in a["by_year"].items():
            for i, key in enumerate(PLAN["models"]):
                out.append(
                    {
                        "分區": name,
                        "年份": year,
                        "完整屆": r["complete"],
                        "方法": key,
                        "原始分": r["raw"][i],
                        "原始分母": r["n"],
                        "均猜原始期望": r["expected"],
                        "跳水分": r["trimmed"][i] if r["trimmed"] is not None else None,
                        "跳水分母": 30 if r["trimmed"] is not None else None,
                        "均猜跳水期望": r["trim_expected"],
                    }
                )
    return (
        pd.DataFrame(out)
        .convert_dtypes()
        .to_csv(sep="\t", index=False, float_format="%.9g", na_rep="—")
    )


def feature_tables(df):
    lines = [
        "# 終期附表三　判準、殘差交互作用與神煞",
        "按任務和條件族統計，重複使用的條件在不同任務分開計。表中位數描述登記的條件集合，沒有把中位數作推論。條件本身對應凍結單步增量，不能解釋成無條件因果效應。原始、校正及等效尾率、對應條件和全文出處見 [統計索引](family.parquet)。",
    ]
    rules = df[df.observed & df.type.eq("rules")]
    out = []
    for (k, fam), g in rules.groupby(["source", "family"], sort=True):
        out.append(
            [
                LABEL[k],
                fam,
                g.school.iloc[0],
                len(g),
                fmt(g.bss.median()),
                int(g["pass"].sum()),
                int(g.equiv_adjusted.sum()),
                int(g.identical.sum()),
                int(g.decision.eq("未定").sum()),
            ]
        )
    lines.append(
        table(
            ["任務", "族", "流派", "項目", "BSS 中位", "優勢", "等效", "同值", "未定"],
            out,
        ).strip()
    )
    lines += [
        "## 神煞各項終期排序",
        "在每個任務內依 BSS 由高到低排列，平手依事前識別碼。此排序只描述終期，不能選擇下一次預測的權重。",
    ]
    ss = rules[rules.family.isin(["SS", "YS"])]
    for k, g in ss.groupby("source", sort=True):
        lines.append("### " + LABEL[k])
        g = g.sort_values(["bss", "id"], ascending=[False, True])
        lines.append(
            table(
                [
                    "識別碼",
                    "條件",
                    "觸發列",
                    "BSS",
                    "ΔLL",
                    "Holm",
                    "置換 p",
                    "TOST Holm",
                    "裁決",
                ],
                [
                    [
                        r.id,
                        r.condition,
                        int(r.coverage_n),
                        fmt(r.bss),
                        fmt(r.delta_ll),
                        fmt(r.holm, 4),
                        fmt(r.perm_p, 4),
                        fmt(r.tost_holm, 4),
                        r.decision,
                    ]
                    for r in g.itertuples()
                ],
            ).strip()
        )
    return "\n\n".join(lines) + "\n"


def selective_tables(data):
    lines = [
        "# 終期附表四　同列覆蓋曲線與職業轉移",
        "按無標籤共識排序列出 20% 至 100% 區間，每次增加十個百分點。同一分數在邊界按比例分攤，故加權列數可有小數。強判與棄權使用個別任務預先鎖定的門檻。兩者的指標都以候選方法計，棄權列亦顯示該方法若不棄權時的結果。完整回退政策見[附表一](models.md)的 R4-Gated。區間與子集不另作篩選或顯著性檢定。",
        "同列 T0 指完全相同一組觀測的一般基準。BSS 和 ΔLL 都依同列 T0 計算。預估命中為較早樣本校準的期望。樣本小或參照損失接近零時比率容易不穩。",
    ]
    for kind, k, d in series(data):
        if kind == "panel":
            continue
        method = (
            "R4-Augmented"
            if kind == "source" and "R4-Augmented" in d["models"]
            else "R4-Stack"
        )
        v = d["selective" if kind == "source" else "consensus"]
        check(
            len(v["grid"]) == 9
            and abs(v["strong"]["n"] + v["abstain"]["n"] - d["baseline"]["n"]) < 1e-8,
            "強判分母不同",
        )
        fields = [
            "策略",
            "加權列",
            "覆蓋",
            "命中",
            "同列 T0 命中",
            "預估命中",
            "LL",
            "同列 T0 LL",
            "ΔLL",
            "Brier",
            "同列 T0 Brier",
            "BSS",
        ]
        rows = []
        for tag, a in [
            *[(f"前 {i}0%", x) for i, x in enumerate(v["grid"], 2)],
            ("強判", v["strong"]),
            ("棄權", v["abstain"]),
        ]:
            row = [tag, f"{a['n']:,.1f}", pct(a["coverage"])]
            if not a["n"]:
                rows.append(row + ["—"] * (len(fields) - 3))
                continue
            rows.append(
                row
                + [
                    pct(a.get("accuracy")),
                    pct(a.get("baseline_accuracy")),
                    pct(a.get("expected_hit")),
                    fmt(a["logloss"]),
                    fmt(a["baseline_ll"]),
                    fmt(a["baseline_ll"] - a["logloss"]),
                    fmt(a["brier"]),
                    fmt(a["baseline_brier"]),
                    fmt(a["bss"]),
                ]
            )
        check(
            abs(v["grid"][-1]["brier"] - d["models"][method]["brier"]) < 1e-10,
            "全覆蓋未對齊 " + k,
        )
        lines.extend(["## " + LABEL[k] + "　" + method, table(fields, rows).strip()])
    transfer = data["source", "occupation"]["transfer"]
    s = transfer["T0"]
    lines.extend(
        [
            "## 現代職業十類機率轉移",
            "以同一批可辨登記職業者檢查十類機率。這是二元主對比的描述性補充，不增加終期檢定或作選模依據。按已登記類別次序的類別數為 "
            + "、".join(map(str, s["class_counts"]))
            + "。",
            table(
                [
                    "方法",
                    "列",
                    "首選命中",
                    "LL",
                    "多類 Brier",
                    "相對 T0 的 BSS",
                    "首選 ECE",
                ],
                [
                    [
                        name,
                        a["n"],
                        pct(a["top1"]),
                        fmt(a["logloss"]),
                        fmt(a["brier"]),
                        fmt(1 - a["brier"] / s["brier"]),
                        fmt(a["top1_ece"]),
                    ]
                    for name, a in sorted(
                        transfer.items(), key=lambda z: (z[0] != "T0", z[0])
                    )
                ],
            ).strip(),
        ]
    )
    return "\n\n".join(lines) + "\n"


def outputs(data, extra):
    df = index(data)
    stream = io.BytesIO()
    df.to_parquet(
        stream, engine="pyarrow", index=False, compression="zstd", compression_level=12
    )
    return {
        "family.parquet": stream.getvalue(),
        "models.md": model_tables(data).encode(),
        "directions.md": direction_tables(data, extra).encode(),
        "editions.tsv": contest(data).encode(),
        "rules.md": feature_tables(df).encode(),
        "selective.md": selective_tables(data).encode(),
    }


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("--check", action="store_true")
    only = args.parse_args().check
    results = verify()
    print(json.dumps(results["family"], ensure_ascii=False))
    for k, val in outputs(unpack(), read(SUPP)).items():
        p = FOLDER / k
        check(len(val) < 10_000_000, "附表超過單檔限制")
        if only or p.exists():
            check(p.read_bytes() == val, "附表重建不同 " + k)
        else:
            with p.open("xb") as fp:
                fp.write(val)
        print(k, len(val))


if __name__ == "__main__":
    main()
