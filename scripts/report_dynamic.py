"""由凍結結果重建動態驗收報告，不重新選模。"""

import argparse

from qimen_lab.data.common import ROOT
from qimen_lab.research.charts import interval_forest
from qimen_lab.research.custody import manifest, read_json
from qimen_lab.research.summary import decision, export, ledger_outcomes

FOLDER = ROOT / "reports/dynamic"
TASKS = {
    "football": "足球主勝",
    "market": "市場首項結算為是",
    "quake": "地震配對時點",
    "fomc": "FOMC 當日上升",
}
SCHOOL = {
    "Qimen": "時家奇門",
    "Day": "日家奇門",
    "Minute": "刻家奇門",
    "Liuren": "大六壬",
    "Meihua": "梅花易數",
    "Liuyao": "六爻納甲",
}
SELECT = {
    "R2-standard": "標準偏移",
    "R2-nested": "內窗選擇",
    "R2-KO": "替身剪枝",
    "R3-sky": "物理星曆",
}
SENSE = {
    "zhirun": "置閏",
    "maoshan": "茅山",
    "yin": "陰盤",
    "minute": "刻代時",
    "jieqi": "節換將",
    "number": "兩數卦",
    "zi": "晚子換日",
    "boundary": "前後十五分積分",
    "no-aux": "除日家納甲",
    "apparent": "真太陽時",
    "minus24": "前一日",
    "opened": "接受交易時刻",
}


def f(a):
    return "未定" if a is None else f"{a:.5g}"


def interval(v):
    return " 至 ".join(f"{a:+.5f}" for a in v["ci95"]) if v["ci95"] else "未定"


def present(data):
    a, b = data["oof"], data["oot"]
    freeze = read_json(manifest("dynamic"))
    telemetry = read_json(FOLDER / "telemetry_audit.json")
    model_count = sum(len(r["models"]) for r in a.values())
    tests = freeze["family_size"]
    plan = read_json(ROOT / "configs/dynamic_trials.json")
    eq = sum(v["equiv_adjusted"] for r in b.values() for v in r["models"].values())
    null = sum(v["equiv_adjusted"] for r in b.values() for v in r["rules"].values())
    replicates = [
        (n, k)
        for n in TASKS
        for k, r in b[n]["models"].items()
        if a[n]["models"][k]["pass"] and r["pass"] and not k.startswith("INC-")
    ]
    singles = [
        (n, k)
        for n in TASKS
        for k, r in b[n]["rules"].items()
        if a[n]["rules"][k]["pass"] and r["pass"]
    ]
    diff = (
        "、".join(TASKS[n] + " " + k for n, k in replicates)
        or "沒有模型在兩個分區都通過"
    )
    n = sum(r["baseline"]["n"] for r in a.values())
    out = sum(r["baseline"]["n"] for r in b.values())
    lines = [
        "# 第三階段　動態時刻、配對事件與客觀外應",
        "",
        f"發現區折外共 {n:,} 列，開放區時外另有 {out:,} 列。地震病例和參照各算一列，兩者成對，不能當成兩個獨立事件。{diff}。兩段都達門檻的單項判準有 {len(singles)} 個。時外經校正達到 ±0.002 技能等效界限的模型對比有 {eq} 項，單項判準有 {null} 項。沒有顯著優勢也未達等效時仍屬未定。",
        "",
        "![折外及時外技能分數](dynamic/intervals.svg)",
        "",
        "## 可重現設計",
        "",
        f"- [事前規約](../configs/dynamic_design.json)、[時間版本](../configs/dynamic_schools.yaml)與[比較清單](../configs/dynamic_trials.json)共登記 {sum(len(v['trials']) for v in plan.values())} 批。每段校正涵蓋 {model_count} 項模型或成對比較及 {tests - model_count:,} 項逐條件檢定，共 {tests:,} 項。沒有刪除零值、相同預測或方向未定的條件。",
        "- 四個外窗各自用三個在前的內窗按 Brier 選擇，所有候選與消融於評分前確定。固定五次比較結束即停。時外在[模型清單](../configs/dynamic_oot_freeze.json)已推送後按來源各讀一次，先寫預測摘要再評分。沒有以時外成績回選權重或錨點。終期尚未使用。",
        "- 足球按分鐘及英國歷史夏令換為 UTC，普通機率為賽前收盤三項去水。主場是可確認的平常場地，未必是當次實際球場。市場只用預定結束前 24 小時已完整的報價格，母題同窗且訓練資料先剔除未結算者。全窗重擬以發現區最後錨點為限，移除未全組結算的 118 筆。FOMC 以歷史市場特徵為基準，反應窗含聲明前時段且樣本很小，只作輔助。",
        "- 地震對同年、月、地點及 UTC 時分秒與毫秒的參照時刻。兩列都各自生成預測，普通機率各 0.5，時間塊按月。參照時刻不保證地區完全無震。評分在條件病例對照樣本內，不能解讀為未來某處的絕對地震率或預警能力。",
        "- [278 項三值條件](../configs/dynamic_rules.json)含 81 天地盤干格、門星神、主客宮生克和五不遇等。日家三日移休，刻家採上游十分鐘柱。時家主日客時，甲遁本旬儀。六壬干支分主客，四課、三傳、九宗門與十二天將分列。梅花及納甲共用時間卦，無投擲資料，數字方案源於時計，無旁觀物象不立方位卦。首項或上升映射為主只是一個固定方向假說。",
        "- 古法使用固定方向，分數除以有效條件數平方根後乘 0.35 取 logistic。偏移模型固定普通對數勝算，用訓練窗標準化和稀疏群組懲罰。成對替身按同層換盤與 500 次時間塊自助篩選，不能保證個別相關條件符合 Model-X 交換性。星曆對照只用普通欄、七體與月相、天體角距、原始週期及可定位時的太陽高度。",
        "- 優勢要求正 BSS、對數損失下降、成對群集單尾 Holm p 及同層置換 p 都小於 0.01。TOST 檢查正負 0.002 的技能界限，另作 Holm。完全相同輸出只報回退。區間為未調整的時間塊 95% 區間，短時段、共同對手或聚集市場可能令區間過窄。",
        "",
        "## 樣本外預測",
        "",
        "| 任務 | 模型 | 折外 BSS | 時外 BSS | 時外區間 | 對數損失 | Brier | AUROC | ECE | Holm p | 置換 p | TOST 校正 p |",
        "|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for name, label in TASKS.items():
        x = a[name]
        z = b[name]
        c = z["baseline"]
        lines.append(
            f"| {label} | 普通，{x['baseline']['n']:,} ／ {c['n']:,} 列 | 0 | 0 | — | {f(c['logloss'])} | {f(c['brier'])} | {f(c['auroc'])} | {f(c['ece'])} | — | — | — |"
        )
        for k, lbl in SELECT.items():
            v = z["models"][k]
            lines.append(
                f"| {label} | {lbl} | {x['models'][k]['bss']:+.5f} | {v['bss']:+.5f} | {interval(v)} | {f(v['logloss'])} | {f(v['brier'])} | {f(v['auroc'])} | {f(v['ece'])} | {f(v['holm'])} | {f(v['perm_p'])} | {f(v['tost_holm'])} |"
            )
    lines += [
        "",
        "## 流派、時間錨點與替代設定",
        "",
        "下表為開放區時外 BSS。單一古法對普通基準的差距包含未校準與未利用賠率的代價。單項替換保留普通資訊的原截止點，不能據此稱提前一天有同樣預測能力。",
        "",
        "| 方法 | 足球 | 市場 | 地震配對 | FOMC |",
        "|---|---:|---:|---:|---:|",
    ]
    methods = {
        **{f"R1-{k}": "古法" + v for k, v in SCHOOL.items()},
        **{f"R2-{k}": "偏移" + v for k, v in SCHOOL.items() if k != "Minute"},
        "R2-standard": "標準方案",
        **{"R2-" + k: v for k, v in SENSE.items()},
    }
    for k, v in methods.items():
        cells = [
            f"{b[n]['models'][k]['bss']:+.5f}" if k in b[n]["models"] else "不適用"
            for n in TASKS
        ]
        lines.append("| " + " | ".join([v, *cells]) + " |")
    lines += [
        "",
        "| 任務 | 全發現內窗選擇 | 已試候選 | 最末連續未達數 | 融合前部署 |",
        "|---|---|---:|---:|---|",
    ]
    for n, lbl in TASKS.items():
        d = freeze["datasets"][n]
        lines.append(
            f"| {lbl} | {SENSE.get(d['inner_choice'], '標準')} | {len(d['trials'])} | {d['trials'][-1]['stale']} | {d['deploy_before_fusion']} |"
        )
    lines += [
        "",
        "## 同層時間移位置換",
        "",
        "每個分區 1,000 組。以同一折的觀測時刻互換，標準時排盤在同層只依時刻，故固定列的普通偏移後直接交換該時刻的整盤對數勝算差。足球限同賽季、聯賽與賠率十分位，市場限同 90 日段與報價十分位，地震只交換同一對，FOMC 限同時間年段。保留相同時間與不可移動列，平手視為未勝。天文樹另保留控制欄重算。",
        "",
        "| 任務 | 分區 | 實際移位率 | 標準 BSS | 虛無 95% 範圍 | 技能 p | 對數損失 p |",
        "|---|---|---:|---:|---|---:|---:|",
    ]
    for n, lbl in TASKS.items():
        for results, part in ((a, "折外"), (b, "時外")):
            t = results[n]["shift"]
            lines.append(
                f"| {lbl} | {part} | {t['moved_share']:.1%} | {t['bss']:+.5f} | {t['null_bss'][0]:+.5f} 至 {t['null_bss'][2]:+.5f} | {f(t['perm_bss'])} | {f(t['perm_ll'])} |"
            )
    p = b["quake"]["paired"]["R2-standard"]
    lines += [
        "",
        f"地震時外 {p['n']:,} 對。標準模型以病例分數較高為勝、同分算半，配對一致率 {p['concordance']:.2%}，其中有 {p['ties']:,} 對同分。",
        "",
        "## 隔離的客觀外應",
        "",
        f"依[量測協定](../configs/telemetry_plan.json)與[來源歸屬](../data/telemetry/README.md)，Open-Meteo 的 ERA5 以 UTC 整點往前取壓力、風速及降水，場地至格點距離中位 {telemetry['distance_km_quantiles'][1]:.2f} 公里、最大 {telemetry['distance_km_quantiles'][-1]:.2f} 公里。GFZ 正式 Kp 取事件前一個已完結三小時區間。Kp 是全球量測，並無當地觀測解析度。未取得座標或完整資料時直接沿用對照機率。兩組來源均有發布時差，不能用於前瞻。",
        "",
        "下列技能相對同一列的指定參照。正數表示該量測降低 Brier，觀測子集只作描述。以標準偏移為參照時另列相對普通模型的全方案檢定。",
        "",
        "| 任務 | 量測 | 參照 | 時外有量測 | 折外全體增量 | 時外全體增量 | 觀測子集 | Holm p | 量測置換 p | 結論 |",
        "|---|---|---|---:|---:|---:|---:|---:|---:|---|",
    ]
    for n, lbl in TASKS.items():
        for k, item in b[n]["exposure"].items():
            for tag, ref in ((f"ENV-{k}-T0", "普通"), (f"INC-{k}", "標準偏移")):
                v = b[n]["models"][tag]
                lines.append(
                    f"| {lbl} | {k} | {ref} | {item['n']:,} ({item['fraction']:.1%}) | {a[n]['models'][tag]['bss']:+.6f} | {v['bss']:+.6f} | {item['observed'][tag]['bss']:+.6f} | {f(v['holm'])} | {f(v['perm_p'])} | {decision(v)} |"
                )
    lines += [
        "",
        "## 重建與核驗",
        "",
        "同一版本可執行 python scripts/verify_dynamic_tables.py、python scripts/verify_discovery_fit.py dynamic、python scripts/verify_oot_receipts.py dynamic 及 python scripts/verify_rule_ledger.py dynamic。它們只驗發現區或歷史紀錄。排盤核驗另見[242 個實際時刻](dynamic/engine_audit.json)。",
        "",
        "[折外模型](dynamic/models_oof.tsv) · [時外模型](dynamic/models_oot.tsv) · [折外判準](dynamic/rules_oof.tsv) · [時外判準](dynamic/rules_oot.tsv) · [判準子紀錄](../experiments/dynamic_rule_outcomes.jsonl) · [量測配對](dynamic/telemetry_audit.json) · [權重檢查](dynamic/fit_checks.json)",
        "",
    ]
    (FOLDER / "intervals.svg").write_text(
        interval_forest(data, TASKS, SELECT, "動態任務對普通基準的 Brier 技能")
    )
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--close", action="store_true")
    data = export("dynamic")
    (ROOT / "reports/stage3_horary_timestamp_benchmark.md").write_text(present(data))
    if parser.parse_args().close:
        print("結案", ledger_outcomes("dynamic", data))
