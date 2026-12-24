"""第四階段同時公開正、負、恆定與資料不足的結果。"""

import argparse
from html import escape

from qimen_lab.data.common import ROOT
from qimen_lab.fusion.protocol import REPORTS
from qimen_lab.fusion.summary import adjusted, close, deployment, exports

NAMES = {
    "wikidata": "六十歲前死亡",
    "cura": "CURA 創作表演",
    "east_asian": "東亞演藝文化",
    "annual": "本人年度死亡",
    "occupation": "現代創作表演",
    "football": "足球主勝",
    "market": "市場首項",
    "quake": "地震配對",
    "fomc": "FOMC",
}


def graph(a):
    out = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="996" height="816" viewBox="0 0 996 816" role="img">',
        "<title>共識覆蓋曲線</title><desc>九個來源各按自己的對稱技能軸顯示。正分表示勝過相同子集的普通機率。</desc>",
        '<rect width="100%" height="100%" fill="#f3f6f6"/><g fill="#163447" font-family="system-ui,sans-serif">',
        '<text x="24" y="38" font-size="23" font-weight="bold">提高共識門檻能改善 Brier 技能嗎？</text>',
        '<text x="24" y="68" font-size="15">左端保留共識最高的 20%，右端包含全部。按來源定標，水準線代表同一批樣本的普通基準。</text>',
    ]
    for i, (k, label) in enumerate(NAMES.items()):
        x = 18 + i % 3 * 324
        y = 90 + i // 3 * 239
        grid = a[k]["selective"]["grid"]
        lim = max(0.0001, max(abs(z["bss"]) for z in grid) * 1.1)
        out += [
            f'<rect x="{x}" y="{y}" width="311" height="224" rx="8" fill="white"/>',
            f'<text x="{x + 15}" y="{y + 29}" font-size="17" font-weight="bold">{escape(label)}</text>',
            f'<path d="M{x + 71} {y + 120}h222" stroke="#8e9ba4"/>',
        ]
        for tick in (1, 0, -1):
            value = f"{tick * lim:+.4f}" if tick else "0"
            out.append(
                f'<text text-anchor="end" x="{x + 64}" y="{y + 124 - tick * 64}" font-size="12">{value}</text>'
            )
        pts = [
            (x + 71 + j * 27.75, y + 120 - z["bss"] * 64 / lim)
            for j, z in enumerate(grid)
        ]
        path = " ".join(f"{u:.2f},{v:.2f}" for u, v in pts)
        out.append(
            f'<polyline points="{path}" stroke="#285b79" stroke-width="2" fill="none"/>'
        )
        for j, ((u, v), t) in enumerate(zip(pts, grid, strict=True)):
            color = "#00795f" if t["bss"] > 0 else "#a64c28" if t["bss"] < 0 else "#777"
            out.append(
                f'<circle cx="{u:.2f}" cy="{v:.2f}" r="3.8" fill="{color}"><title>{t["coverage"]:.0%} 覆蓋，BSS {t["bss"]:+.6f}</title></circle>'
            )
            if j % 2 == 0:
                out.append(
                    f'<text text-anchor="middle" x="{u:.2f}" y="{y + 206}" font-size="12">{t["coverage"]:.0%}</text>'
                )
    return "\n".join(out + ["</g></svg>", ""])


def show(v):
    return "未估" if v is None else f"{v:.4f}"


def present(a):
    use = deployment(a)
    m = sum(len(v["models"]) for v in a.values())
    q = sum(len(v["rules"]) for v in a.values())
    e = sum(t["eligible"] for v in a.values() for t in v["models"].values())
    u = sum(t["eligible"] for v in a.values() for t in v["rules"].values())
    eq = [
        sum(t["equiv_adjusted"] for v in a.values() for t in v[k].values())
        for k in ("models", "rules")
    ]
    lines = [
        "# 第四階段　多系統融合、共識與新規則",
        "",
        f"**{m} 項模型或閘門中 {e} 項達採用門檻。{q:,} 個候選中 {u} 項獲得跨年代複驗資格。** 九個來源共有 {sum(v['baseline']['n'] for v in a.values()):,} 列發現區折外預測。不同來源的時間、對象與事件率不同，不能以列數當作獨立人數或合成一個準確率。校正後落入 ±0.002 技能等效帶的模型對比有 {eq[0]} 項，逐條件有 {eq[1]:,} 項。",
        "",
        "## 先看表面改善有沒有通過兩種對照",
        "",
        "下表採非負堆疊，ΔLL 為普通對數損失減堆疊損失。正值代表改善。置換的是同來源、同折、同層的對數勝算增量，並未重新發掘規則。分析以鎖定的早期預測為條件。",
        "",
        "| 來源 | 折外列 | 普通 Brier | 融合 Brier | BSS | ΔLL | Holm p | 置換 p | 部署 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for k, lbl in NAMES.items():
        v = a[k]["models"]["R4-Stack"]
        lines.append(
            f"| {lbl} | {v['n']:,} | {a[k]['baseline']['brier']:.6f} | {v['brier']:.6f} | {v['bss']:+.6f} | {v['delta_ll']:+.6f} | {v['holm']:.5g} | {v['perm_p']:.5g} | {use[k]['route']} |"
        )
    lines += [
        "",
        "六十歲前死亡的融合相對普通基準有改善，未能勝過同層置換。CURA 的置換結果較強，但納入全部候選後未通過 Holm。東亞樣本類別很不平衡。任何一項單獨達標都不足以採用。",
        "",
        "## 可檢查的限制",
        "",
        "- 先前樣本的同來源折外預測用作校準資料。每次以普通對數勝算為偏移，在非負且總和不大於一的係數範圍內最小化對數損失，L2 懲罰係數為 0.002。每一個測試時間塊嚴格在訓練時間塊之後。第一外窗和先前資料不足 80 列時採普通基準，故 FOMC 不提供有效的融合驗證。市場排除母題中尚未全部結算的紀錄。",
        "- [殘差與增量相關表](fusion/correlation.tsv)只比較同一批人的模型。誤差定義為 Y−P，增量定義為 P−P₀。共同結果及強基準會令誤差高度相關，不能直接據以主張流派相同。恆定增量的相關留空。未在歷史人物補上占問時刻。沒有同人同一事件雙時刻資料，雙時間貝葉斯更新可用樣本為 0。實作在獨立性成立時只加兩個相對共同先驗的對數似然比，無實證結論。",
        "- 只有第一個驗證窗之前的資料用於提案。24 個二分欄依熵與族次序決定，逐一保留 276 個 FAST 欄位對。選出的 12 個 EBM 交互扣除訓練 Fisher 內積下的主項。12 棵深度二回歸樹的 48 條葉路徑以 L1 組合。逐項效果和整體模型效果分開。八個來源適用，FOMC 初段只有 23 列。時間短者無法主張跨年代穩定。",
        f"- 同區 {m + q:,} 項一起做 Holm 及 BH。採用條件有 BSS 至少 0.002、對數損失降低、配對時間塊 Holm p 和 1,000 次同層置換 p 均小於 0.01、BH q 至多 0.05。逐項另需四折至少三折同向，至少兩個各含 60 列的年代中有四分之三同向。對照先前的年度及終生資料可能重疊。此處為發現區分析，終期將維持相同權重。",
        "",
        "## 共識覆蓋及判棄",
        "",
        "![九個來源的覆蓋曲線](fusion/coverage.svg)",
        "",
        "票熵以各流派及星曆的等票二元決策計算，平手各半。共識分數為一減票熵後乘平均絕對機率幅度。單調命中率校準及強判門檻只用較早折外資料。表中前兩組按每折事後可觀察的無標籤共識排序，並列按比例計，描述的是同一子集的技能。實作閘門固定為既往第八十分位且共識大於零，故實際覆蓋不必等於 20%。",
        "",
        "| 來源 | 前 20% 準確率 | 同子集普通 | 前 20% BSS | 全覆蓋 BSS | 實際強判率 | 強判命中 | 強判預估命中 |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for k, lbl in NAMES.items():
        r = a[k]["selective"]
        t = r["grid"][0]
        v = r["strong"]
        lines.append(
            f"| {lbl} | {t['accuracy']:.2%} | {t['baseline_accuracy']:.2%} | {t['bss']:+.6f} | {r['grid'][-1]['bss']:+.6f} | {v['coverage']:.2%} | {show(v.get('accuracy'))} | {show(v.get('expected_hit'))} |"
        )
    lines += [
        "",
        "強判率和準確率容易受原本賠率、低基率及強烈類別不平衡影響。若普通模型在同一子集已有同等命中，不能把該命中率歸功於術數。",
        "",
        "## 事前方向與事後可解釋性",
        "",
        "以下只統計有預定極性的淨條件。先固定方向為所有有效條件帶符號加總且不平手。事後可解釋允許結果已知後任取一條同向判準。反轉結果是將同一批觀察的正負交換來檢查方向彈性，沒有把反轉資料當真實標籤訓練。",
        "",
        "| 來源 | 同時有兩個方向 | 只有一個方向 | 非平手覆蓋 | 事前非平手命中 | 任選能解釋 | 反轉仍能解釋 |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for k, lbl in NAMES.items():
        t = a[k]["directional"]["All"]
        lines.append(
            f"| {lbl} | {round(t['both'] * t['n']):,}/{t['n']:,} | {t['unique']:.3%} | {t['net_coverage']:.2%} | {show(t['net_accuracy'])} | {t['posthoc']:.3%} | {t['reversed']:.3%} |"
        )
    lines += [
        "",
        "## 可重現紀錄",
        "",
        "執行 python scripts/verify_fusion.py 可由已存條件、底層機率與權重重建各外窗，無須重擬。CURA 在公開複本限核驗權重與摘要。",
        "",
        "[方案](../configs/fusion_plan.json) · [條件](../configs/interaction_rules.json) · [模型與校正](fusion/models.tsv) · [逐條件穩定性](fusion/rules.tsv) · [各覆蓋率](fusion/coverage.tsv) · [分流派方向](fusion/specificity.tsv) · [重算檢查](fusion/checks.json) · [部署策略](../configs/production_routes.json)",
        "",
        "凍結版本以 [模型清單](../configs/frozen_models_manifest.json) 為準。終期不依賽題或已見答案修正條件、模型、語意或先驗。",
        "",
    ]
    (REPORTS / "coverage.svg").write_text(graph(a))
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--close", action="store_true")
    data = adjusted()
    exports(data)
    (ROOT / "reports/stage4_fusion_and_new_rules.md").write_text(present(data))
    if parser.parse_args().close:
        close(data)
