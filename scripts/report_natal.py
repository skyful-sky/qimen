"""將兩段既有結果合併為可稽核報表。無選模與重擬。"""

import argparse

from qimen_lab.data.splits import ROOT
from qimen_lab.research.custody import manifest, read_json
from qimen_lab.research.summary import decision, export, ledger_outcomes

NAMES = {
    "wikidata": "Wikidata 60 歲前死亡",
    "cura": "CURA 創作表演",
    "annual": "年度本人死亡",
    "occupation": "現代創作表演",
    "east_asian": "東亞演藝文化",
}
LABELS = {
    "T0": "普通基準",
    "R2-standard": "全條件",
    "R2-nested": "內窗所選",
    "R2-KO": "替身剪枝",
    "R3-sky": "物理星曆",
    "R2-no-SS": "去神煞",
    "R2-no-aux": "去輔煞與講義附加",
    "R2-leap": "閏月歸本月",
    "R2-zi": "晚子換日",
    "R2-boundary": "時界積分",
    "R2-apparent": "真太陽時",
    "H2H-Tianji": "偏移天紀對飛星",
    "H2H-classic": "古法天紀對飛星",
}
SCHOOLS = {
    "Ziping": "子平",
    "Qiongtong": "調候",
    "Mangpai": "賓主",
    "Tianji": "天紀",
    "Sanhe": "三合",
    "Feixing": "飛星",
    "Qimen": "出生奇門",
    "Shensha": "神煞",
}


def fmt(v):
    return "未定" if v is None else f"{v:.5g}"


def label(k):
    a, _, b = k.partition("-")
    return LABELS.get(k, ("古法" if a == "R1" else "偏移") + SCHOOLS.get(b, b))


def interval(r):
    if not r.get("ci95"):
        return "未定"
    return " 至 ".join(f"{v:+.5f}" for v in r["ci95"])


def present(data):
    dev, oot = data["oof"], data["oot"]
    freeze = read_json(manifest("natal"))
    definitions = read_json(ROOT / "configs/natal_rules.json")["rules"]
    defns = {v["rule_id"]: v for v in definitions}
    ledger = read_json(ROOT / "configs/natal_trials.json")
    batches = sum(len(v["trials"]) for v in ledger.values())
    units = sum(len(r["rules"]) for r in oot.values())
    m = freeze["family_size"]
    names = list(NAMES)
    passed = [
        (name, k)
        for name in names
        for k, r in oot[name]["models"].items()
        if r["pass"] and not k.startswith("H2H")
    ]
    rep = [(name, k) for name, k in passed if dev[name]["models"][k]["pass"]]
    replicated = [
        (n, k)
        for n in names
        for k, v in oot[n]["rules"].items()
        if v["pass"] and dev[n]["rules"][k]["pass"]
    ]
    eq = sum(v["equiv_adjusted"] for r in oot.values() for v in r["models"].values())
    lines = [
        "# 第二階段　命理增量與神煞消融",
        "",
        f"開放區時外共 {sum(v['baseline']['n'] for v in oot.values()):,} 筆任務觀察。有 {len(passed)} 個相對普通基準的模型對比同時達到成對 Holm、同層負控制與對數損失門檻，當中 {len(rep)} 個在發現區也過關。跨兩段通過的單項條件有 {len(replicated)} 個。時外有 {eq} 個模型對比在校正後達到等效界限。不同目標分開計算，年度與終生樣本部分重疊，總筆數不能當作獨立人數。",
        "",
    ]
    if not rep:
        lines.extend(
            [
                "**沒有跨兩段重現的優勢。** 不以某一組正分、單一星曜的命中或排名作因果判斷。這些界限適用於本樣本、目標、時間與可執行版本，不能推到其他解讀或一般人口。",
                "",
            ]
        )
    else:
        lines.extend(
            [
                "跨兩段通過的組合為"
                + "、".join(NAMES[n] + label(k) for n, k in rep)
                + "。仍須等終期檢驗。",
                "",
            ]
        )
    lines += [
        "## 可檢查的設計",
        "",
        f"- [預案](../configs/natal_design.json)與[共同學習程序](../configs/learning_plan.json)在比較之前推送。[清單](../configs/natal_trials.json)列 {batches} 批試驗，實際每分區有 {m - units} 個模型或直接對比、{units:,} 個單項條件，共 {m:,} 項。兩個分區分別調整，沒有刪除未觸發、方向為零或無效模型。目標、正解和個人姓名不進入盤面。",
        "- 兩項主要任務為歷史人物 60 歲前死亡與 CURA 檔內創作表演。另三項為次要任務。年度樣本限元旦在世者，每人一個預定風險年。職業模型估計給定資料庫入選條件下的機率。來源與選擇偏差見[第一階段](stage1_track0_and_ceiling.md)。出生年排序只能檢查跨世代轉移，歷史人物的入庫與長期結果有存活和收錄偏差。",
        "- [489 欄規則](../configs/natal_rules.json)取三值。十神與賓主在時間不明時只用三柱。調候、神煞及紫微按十二時支等權積分，性別未載則兩盤等權。古法逐盤先轉機率，偏移模型使用平均條件。時界試驗按前後十五分鐘與原時刻 1、2、1 積分。CURA 保留歷史標準時，座標精度有限。出生奇門只用實際出生時刻，晚子遵循原局。沒有把住宅資料、占問當下或傳記印象補成輸入。",
        "- 調候細則 362 條依日干月支合成 120 欄。天紀使用 78 種可達格局及由 26,289 條確定講義抽出的 24 個星宮條件。6 個原版標示不可達的格局排除。講義條件只有星宮結構，其他講解沒有訓練標籤。神煞 71 個本命、50 個歲運，後者限觀察年。詳[差分計數](natal_keys.json)與[講義索引](../configs/tianji_conditions.json)。",
        "- 古法零擬合分數以預定方向加總，除以有效條件數平方根，再乘 0.35 取 logistic。未提供方向時回到 0.5。現代目標極性是研究操作假設。偏移模型在固定普通對數勝算上加稀疏條件，單學派與全條件分列。替身用同層換盤和 knockoff+ 尾數比，q 門檻 0.05。另做 500 次區塊自助，單步係數 90% 區間落入 ±0.02 對數勝算者剪除。整盤可交換不保證每一欄的 Model-X 交換性，替身 q 僅作篩選。",
        "- 星曆樹只用普通控制、七體地心黃經、月相、各對大圓距離的一二階諧波及干支序數。有座標及時刻才取太陽高度。日期級僅使用 UTC 日內十二個中點的平均。四個外窗與三個內窗都按時間向前及群組隔離。固定設定、證據檔及選擇摘要見[時外凍結清單](../configs/natal_oot_freeze.json)。",
        "- 同層為同一外窗、出生年、季、性別和區域。1,000 次整盤置換以普通殘差與對數勝算增量的內積為單尾統計量，加一校正。物理對照逐次保留普通特徵重算天體輸入。成對 BSS 以時間塊影響函數估計 95% 區間與單尾 p。Holm 控制家族錯誤，BH 列出探索性 q。優勢要求 BSS 正、對數損失下降、Holm p 和置換 p 都低於 0.01。TOST 另成族，界限 ±0.002，校正後 p 低於 0.05 才標等效。完全回退到相同預測者不作等效主張。等效限於這套估計器在該任務下的風險分數，強收縮本身就可能令係數很小，不能據此認定對應條文在所有人群無效。",
        "",
        "## 來源及停調決策",
        "",
        "|來源|外窗人次|時外人次|時外可置換|內窗最後選項|連續未達標|保留替身項|部署候選|",
        "|---|---:|---:|---:|---|---:|---:|---|",
    ]
    for n in names:
        f = freeze["datasets"][n]
        mo = read_json(ROOT / f"models/natal/{n}.json")
        lines.append(
            f"|[{NAMES[n]}](natal/{n}_inner.json)|{dev[n]['baseline']['n']:,}|{oot[n]['baseline']['n']:,}|{oot[n]['movable']:,}|{label('R2-' + f['inner_choice'])}|{f['trials'][-1]['stale']}|{sum(mo['knockoff']['selected'])}|{label(f['deploy_before_fusion'])}|"
        )
    lines += [
        "",
        "候選方案只用發現區評估，內窗選擇不保證能勝過普通基準。連續五次未有通過校正且改善至少 0.002 的候選即停止，較短的既定清單用盡後同樣不再調整。單一學派比較沒有轉作新調參。",
        "",
        "## 時外模型表",
        "",
        "[折外全部模型](natal/models_oof.tsv)及[時外全部模型](natal/models_oot.tsv)包含命中率、對數損失、Brier、AUROC、ECE、90% 和 95% 區間、原始及校正 p、置換 p、BH q 與 TOST。下表列全體來源各路線。分數越高的 BSS 代表相對普通基準的 Brier 改善。",
        "",
    ]
    for n in names:
        b = oot[n]["baseline"]
        lines += [
            "### " + NAMES[n],
            "",
            "|模型|折外 BSS|時外對數損失|Brier|時外 BSS|AUROC|ECE|置換 p|Holm p|等效 Holm p|",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
            f"|普通基準|0|{b['logloss']:.5f}|{b['brier']:.5f}|0|{fmt(b['auroc'])}|{b['ece']:.4f}|—|—|—|",
        ]
        for tag in ledger[n]["trials"]:
            if tag.startswith(("UNIT-", "H2H-")):
                continue
            a = dev[n]["models"][tag]
            r = oot[n]["models"][tag]
            note = "＊" if r["identical"] else ""
            lines.append(
                f"|{label(tag)}{note}|{a['bss']:+.5f}|{r['logloss']:.5f}|{r['brier']:.5f}|{r['bss']:+.5f}|{fmt(r['auroc'])}|{r['ece']:.4f}|{fmt(r['perm_p'])}|{fmt(r['holm'])}|{fmt(r['tost_holm'])}|"
            )
        lines.append("")
    lines += [
        "＊代表與基準預測相同。此時 p 值以 1 計入多重比較。",
        "",
        "## 天紀對飛星",
        "",
        "兩者在同一批人上成對比較。此表 BSS 分母改為飛星 Brier，正值有利天紀。另須回看各自與普通基準的比較。",
        "",
        "|來源|模型|折外 BSS|時外 BSS|95% 區間|置換 p|Holm p|判讀|",
        "|---|---|---:|---:|---|---:|---:|---|",
    ]
    for n in names:
        for k in ("H2H-classic", "H2H-Tianji"):
            r = oot[n]["models"][k]
            lines.append(
                f"|{NAMES[n]}|{label(k)}|{dev[n]['models'][k]['bss']:+.5f}|{r['bss']:+.5f}|{interval(r)}|{fmt(r['perm_p'])}|{fmt(r['holm'])}|{decision(r)}|"
            )
    lines += [
        "",
        "## 神煞與格局增量排名",
        "",
        "每欄依訓練窗單獨取一次固定懲罰的 Newton 更新，評估加到普通偏移後的損失。只按折外 BSS 排序後追看時外變化。留存[全部折外條件](natal/rules_oof.tsv)與[全部時外條件](natal/rules_oot.tsv)，包括觸發數、替身 q、訓練區間及實際校正分母。下表各來源分列神煞和其他條件的前三名。",
        "",
        "|來源|規則|學派與條件|折外 BSS|時外 BSS|時外 95% 區間|BH q|置換 p|",
        "|---|---|---|---:|---:|---|---:|---:|",
    ]
    for n in names:
        for shensha in (True, False):
            items = [
                (k, v)
                for k, v in dev[n]["rules"].items()
                if (k[:2] in ("SS", "YS")) == shensha
            ]
            for k, v in sorted(items, key=lambda z: (-z[1]["bss"], z[0]))[:3]:
                r = oot[n]["rules"][k]
                rule = defns[k]
                lines.append(
                    f"|{NAMES[n]}|{k}|{rule['school']} · {rule['condition']}|{v['bss']:+.6f}|{r['bss']:+.6f}|{interval(r)}|{fmt(r['bh'])}|{fmt(r['perm_p'])}|"
                )
    lines += [
        "",
        "## 重建與隔離",
        "",
        "1. 安裝專案的 data、engines、research、test 選項與鎖定的 Node 套件。先按[第一階段](stage1_track0_and_ceiling.md)核對發現區及已授權來源。",
        "2. 依序執行 python scripts/audit_natal_sources.py、python scripts/natal_cache.py、python scripts/natal_bazi_cache.py、python scripts/compile_natal_rules.py、python scripts/audit_natal_keys.py。",
        "3. 對上表資料鍵執行 python scripts/build_natal.py 和 python scripts/natal_features.py。標準特徵壓縮值除以 24，透過 index 表對回原順序，CURA 只發行摘要。排盤快取與保留明文不入 Git。",
        "4. 在登記後、時外凍結前的提交以 python scripts/run_discovery.py 加來源鍵重建發現區。已完成的分析禁止覆寫。時外段由 scripts/freeze_oot.py 與 scripts/confirm_oot.py 鎖定版本和排他申領，不提供重設入口。",
        "5. python scripts/report_natal.py 僅用摘要重建報告。終期與競賽答案在本階段仍隔離。",
        "",
    ]
    from qimen_lab.research.charts import interval_forest

    series = {
        k: label(k)
        for k in (
            "R2-standard",
            "R2-no-SS",
            "R2-Tianji",
            "R2-Feixing",
            "R2-nested",
            "R3-sky",
        )
    }
    fig = interval_forest(
        data,
        {k: NAMES[k] for k in ("wikidata", "cura")},
        series,
        "主要命理任務的 Brier 技能分數",
    )
    (ROOT / "reports/natal/intervals.svg").write_text(fig)
    lines[2:2] = ["![主要模型的區間](natal/intervals.svg)", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--close", action="store_true")
    args = p.parse_args()
    data = export("natal")
    page = present(data)
    (ROOT / "reports/stage2_natal_ablation_and_shensha_ranking.md").write_text(page)
    if args.close:
        print("結案", ledger_outcomes("natal", data))
