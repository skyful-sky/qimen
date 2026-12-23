"""由公開摘要及權限核驗重建第一階段驗收報告。"""

import json

from qimen_lab.data.splits import ROOT, NAMES
from qimen_lab.data.custody import check_sources
from qimen_lab.ledger import read_events
from qimen_lab.research.charts import calibration_plot

B = ROOT / "reports/baselines"
NAMES_ZH = {
    "wikidata": "Wikidata 60 歲前死亡",
    "cura": "CURA 創作表演職業",
    "football": "英格蘭主場勝",
    "annual": "Wikidata 單年本人死亡",
    "east_asian": "東亞演藝文化職業",
    "occupation": "現代創作表演職業",
    "market": "Polymarket 是方結算",
    "quake": "USGS 地震時刻配對",
    "fomc": "FOMC 當日指數上漲",
}
TESTS_ZH = {
    "ymd": "同公曆年月日",
    "three": "同三柱",
    "four": "同四柱",
    "ziwei": "同紫微配置",
    "kickoff": "同日柱與時支",
}
PRIMARY = ("wikidata", "cura", "football")


def read(path):
    return json.loads(path.read_bytes())


def fmt(a):
    return f"{a:.5f}" if a is not None else "不適用"


def report():
    digest = check_sources()
    runs = {n: read(B / f"{n}.json") for n in NAMES}
    uncertainty = read(B / "uncertainty.json")
    meta = {n: read(ROOT / f"data/discovery/manifests/{n}.json") for n in NAMES}
    twins = read(B / "chart_twins.json")
    semantic = read(B / "parser.json")
    metaculus = read(B / "metaculus.json")
    contest = read(ROOT / "reports/contest_audit.json")
    events = read_events(ROOT / "experiments/forking_paths_ledger.jsonl")
    ids = [
        r["exp_id"]
        for r in events
        if r["event"] == "register" and r["exp_id"].startswith("G1-")
    ]
    closed = [
        r["exp_id"]
        for r in events
        if r["event"] == "close" and r["exp_id"].startswith("G1-")
    ]
    checks = [
        all(runs[n]["T0-Stat"]["ece"] < 0.05 for n in PRIMARY),
        len(twins) == 5 and all(r["permutations"] == 1000 for r in twins.values()),
        semantic["valid_rate"] >= 0.98,
        sorted(ids) == sorted(closed),
        set(runs) == set(NAMES_ZH),
    ]
    if not all(checks):
        raise ValueError("第一階段驗收證據不全")
    labels = ["Wikidata 早逝", "CURA 職業", "英格蘭足球主勝"]
    plot = calibration_plot([(z, runs[n]["T0-Stat"]) for z, n in zip(labels, PRIMARY)])
    (ROOT / "reports/figures/baseline.svg").write_text(plot)
    out = [
        "# 第 1 階段｜機率基準與同盤一致性",
        "**G1 通過。** 三項預先指定的普通基準在向前驗證中，十等寬箱校準誤差皆低於 0.05。五項群聚檢驗未找到校正後優勢。此處尚未訓練術數模型，也沒有對競賽答案評分。",
        "## 主要檢查",
        "![三項主要基準的可靠度圖](figures/baseline.svg)",
        "對角線代表理想校準。小圓的誤差不確定性高。ECE 是各箱樣本比例加權的預測平均與觀察比例之絕對差。分箱樣本數及各外窗個別值見下表資料連結。校準不足或沒有區辨力的輔助任務不與主資料合併平均。",
        "以二元結果計算 Brier = mean[(p−y)²]，對數損失 = −mean[y log p + (1−y) log(1−p)]。機率界限為 0.001 及 0.999。BSS = 1 − Brier(模型) / Brier(T0)，同一任務同一驗證列比較。二元均勻亂猜的 Brier 為 0.25，對數損失為 ln 2，機率平手期望命中率 50%。",
        "下表首三列為[原定主要資料集](../configs/zone1_design.json)。頻率欄是訓練集既往頻率的 Brier。其餘指標屬 T0-Stat。",
        "|來源與目標|驗證列|事件率|頻率 Brier|對數損失|Brier|AUROC|ECE|命中率|\n|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, label in NAMES_ZH.items():
        a = runs[key]["T0-Stat"]
        out[-1] += (
            f"\n|[{label}](baselines/{key}.json)|{a['n']:,}|{a['rate']:.3%}|{runs[key]['T0-Freq']['brier']:.5f}|{a['logloss']:.5f}|{a['brier']:.5f}|{fmt(a['auroc'])}|{a['ece']:.5f}|{a['accuracy']:.3%}|"
        )
    out += [
        "### 抽樣不確定性",
        "以下是在看到初始點估計後另行登記的精度檢查。把完整時間區段作為單位有放回重抽 2,000 次，保留區段內相關性。列固定預測的百分位區間，不涵蓋重新擬合、相鄰時段依賴或資料庫選擇偏差。ECE 非負且有有限樣本偏差，驗收沿用原定點估計。另以 sklearn 逐項核驗 Brier 及對數損失。",
        "|來源|時間區段數|對數損失 95% 區間|Brier 95% 區間|ECE 95% 區間|\n|---|---:|---:|---:|---:|",
    ]
    for key, label in NAMES_ZH.items():
        r = uncertainty[key]
        vals = [
            "–".join(fmt(a) for a in r["ci95"][m]) for m in ("logloss", "brier", "ece")
        ]
        out[-1] += f"\n|{label}|{r['blocks']}|" + "|".join(vals) + "|"
    out += [
        "## 時間與個人分區",
        "先依完整時間區段的累積樣本中點分出最新約 15%，只供第 5 階段最終評估。餘下資料的最新約 15% 作開放區時外確認。目前的向前驗證資料包含初訓期和四個外窗，前三類人員資料以完整出生年為最小更新單位。當年不更新。年度風險集按觀察年前推，現代職稱每外窗重估。內窗只使用外窗開始以前的組別。市場剔除尚未結算的訓練列。地震的實際與參照時刻成對保留。",
        "|樣本單位|可用總數|發現含初訓|開放區時外|第 5 階段保留|\n|---|---:|---:|---:|---:|",
    ]
    for key, label in NAMES_ZH.items():
        m = meta[key]
        r = [m["parts"][v]["rows"] for v in ["discovery", "oot", "confirmation"]]
        out[-1] += (
            f"\n|[{label}](../data/discovery/manifests/{key}.json)|{sum(r):,}|{r[0]:,}|{r[1]:,}|{r[2]:,}|"
        )
    cl = {n: v["cleaning"] for n, v in meta.items()}
    w = cl["wikidata"]
    occ = cl["occupation"]
    roles = runs["occupation"]["T0-Role"]
    fo = cl["football"]
    mk = cl["market"]
    a = runs["football"]["T0-Open"]
    out += [
        "## 來源、適用範圍及遺漏",
        "### 出生及年度資料",
        f"""[Wikidata](https://query.wikidata.org/) 1810–1919 年每年等距分成 52 段各抽一天，另查 1 月 1–10 日。採人類實體、公曆、最佳位階、生日與忌日精度 11。{w["unique"]:,} 個匿名鍵，衝突 {w["dropped"]["conflicting_values"]:,}，年齡超出 0–105 歲 {w["dropped"]["invalid_age"]:,}。元旦 {w["jan_1_to_10"][0]:,} 筆，後九日日均 {w["jan_baseline"]:,.2f} 筆，比為 {w["jan_ratio"]:.3f}。全數元旦及額外探測日剔除。P27 取最小實體編號作國籍代理並標示多國籍。國籍可能在事後改變，不能當作確定出生地。每份結果內的匿名鍵唯一。""",
        "普通人口模型含出生年三次 B 樣條、出生年與目標年、足歲、性別、區域、年內一二次正餘弦。精確時刻資料另含時刻諧波與經緯度，採 L2 邏輯、十年半衰及先前三年收縮校正。[參數與推斷規則](../configs/validation_plan.json) 固定。對職業使用出生截面，並無入行年。對 60 歲前死亡使用固定上限。兩者無法由固定的年齡變數估算年齡效果。全數為回溯選入的已故或知名人物，未校正未入庫人口或刪失，不能推論當代個人壽命。",
        "[年度附加檢驗](../configs/annual_plan.json) 在累積分類結案之後、取得年度標籤之前登記。每位原有樣本只取一個年初仍在世的觀察年，足歲 59–61。觀察年與個人均不跨窗。其人員與累積分類重疊，兩項不可視作獨立複現，亦不可合併人數。低事件率下高命中率不代表預測技術。",
        "CURA 六卷標準時間為 GMT 或 CET，座標屬地區首府，性別未知。15,925 行扣 17 筆重印範例及 2 筆時地錯誤後 15,906 筆。按時地合併與排除標籤衝突，限制各卷出生年共同涵蓋的 1817–1918 年後為 13,390 筆。原作者限制重製，逐人資料不入版控。創作表演涵蓋第四、六卷及第五卷演員。職業檔、年代及國家偏差很強。東亞 2,284 位公眾人物以來源演藝或文化類別為正例，類別高度不平衡。",
        f"""[現代職業附加檢驗](../configs/occupation_plan.json) 在初始基準結案後另行登記。1920–1980 年每年 12 個日期另加元旦探測。元旦 {occ["jan_1_to_10"][0]:,} 筆，後九日日均 {occ["jan_baseline"]:,.2f}，倍率 {occ["jan_ratio"]:.3f}，同樣全數剔除。僅保留 P106 命中十類中唯一一類的資料。多項邏輯十分類以逐類平方誤差加總，對數損失 {roles["logloss"]:.5f}，Brier {roles["brier"]:.5f}，首選命中率 {roles["top1"]:.2%}，首選 ECE {roles["top1_ece"]:.4f}。不與二元 Brier 直接對照。人名、傳記、職稱原文不作模型輸入。各檔獨立，不用姓名跨檔連接，無法保證不同檔案沒有同一人。""",
        "Astro-Databank 公開入口只回傳瀏覽器驗證畫面，未繞過。合規入口已有 AA/A、剔除生日正負 1.5 日、排除 (0,0) 及本人死亡與親屬死亡分開的檢查。沒有把未取得的來源計入驗證。",
        "### 動態事件",
        f"""2019/20–2025/26 英格蘭五級聯賽。用 Europe/London 將開賽分鐘轉為 UTC。三向平均賠率取倒數再歸一，主比較為主勝收盤機率，{fo["no_open"]} 場缺開盤。可比開盤驗證列 {a["n"]:,}，相對相同列收盤的 BSS 為 {a["bss"]:.5f}。{fo["geolocated"]:,} 場可對應當季通常主場，其中地理向前驗證 {runs["football"]["T0-Geo"]["n"]:,} 場。考慮數支球隊搬遷，但臨時改場、實際開球延誤不完全可知。不得在開賽前 24 小時的預測中使用收盤賠率。""",
        f"""Polymarket 按[市場抽樣方案](../configs/market_sample.json)取得 {mk["windows"]} 個時間窗。Gamma 原始 {mk["raw"]:,} 筆，符合明確雙向結算、帶開市與截止時刻等條件者 {mk["candidates"]:,} 筆。資料 API 獨立查價，須在預定截止前 24 小時已完成整個報價桶，且報價未過期。剔除缺可靠報價 {mk["without_prior"]:,} 筆及多錨點母事件 {mk["multi_date_parent_rows"]:,} 筆。剩 {mk["event_groups"]:,} 個母事件。時窗上限及提前市場資訊使樣本有選擇偏差。報價可能早已反映現實中已發生的結果，正式結算未必是新聞出現時間。""",
        f"""Metaculus {metaculus["requested"]} 題有 {metaculus["public_history"]} 題可用的公開歷史共識，沒有以結算結果反推先驗。美國聯準會公開日曆及歷史索引核對下午兩時的聲明，指數方向從前個交易日收盤到當日收盤，包含公告前走勢。僅限描述，小樣本 ECE 高，不能作高頻因果判讀。""",
        "USGS 全球 M≥5.5 審查完成的地震，1990–2025 年。每個事件從同月其他日均勻抽取相同經緯度、UTC 時分秒與毫秒的參照時點，排除同期同點碰撞。兩列對稱設計使零模型恆為 0.5。分母是人為設計的配對，不是自然地震發生機率。未去叢集的餘震會降低有效樣本數。",
        "## 同盤一致性及置換分布",
        "殘差 r = y − p₀。以盤組內所有人對求 rᵢrⱼ 的平均。若同一盤組有 n 人、正例 a 人，最多事後命中 max(a,n−a) 人。表內「組內上界」只計至少二人的重複組，允許事後知道各組標籤。它約束本樣本只按該盤給單一確定分類的預測器，不能當作可實現的樣本外成績。每對並不獨立。",
        "對照為同年季排除同盤後所有候選對的精確期望，按每層同盤對數加權。可配對欄位僅含參照足夠的層。置換另固定可觀察性別和國籍或地區，單例不變。足球在同外窗、聯賽、賽季與收盤機率十分位內重排。五項均用 1,000 次同層排列，單尾 p 加一校正，Holm 與 BH 以五項為同一檢定族。",
        "|定義|全部對數|可配對數|可配同盤一致|年季對照|組內上界|置換 p|Holm|BH q|\n|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for key, label in TESTS_ZH.items():
        v = twins[key]
        c = v["control"]
        out[-1] += (
            f"\n|{label}|{v['pairs']:,}|{c['matched_pairs']:,}|{fmt(c['observed'])}|{fmt(c['reference'])}|{fmt(v['oracle_accuracy'])}|{fmt(v['raw_p'])}|{fmt(v['holm'])}|{fmt(v['bh'])}|"
        )
    out += [
        "[每次置換值](baselines/permutation_null.parquet)與[空分布區間](baselines/chart_twins.json)。同三柱按日期中午的年月日柱，不虛構出生時辰。紫微需兩種性別情境下十二宮星曜、命身、四化等配置均同。日期與三柱在此抽樣框內產生同一批配對，不能當作兩次獨立驗證。少量精確時盤重複不足以證明等效。",
        "## 競賽選項隔離",
        f"""[詞組與投影設計](../configs/parser_protocol.json)。{semantic["domains"]} 個領域，{semantic["exact"]}/{semantic["total"]} 個匿名欄位測試相符，未知 {semantic["unknown_abstentions"]}/{semantic["unknown_total"]} 棄權，禁止欄位 {semantic["blocked"]}/{semantic["blocked_total"]} 拒收。這是限定模板的精度，未估真實題目涵蓋率。T0-NoChart 只按選項長度、數字、明確程度和絕對詞計先驗。模型與一般基準在相同原子事件的對數似然比相加。沒有可識別事件或對應資料的題目退回基準。""",
        f"""只由[第 0 階段公開摘要](contest_audit.json)可算完整原始 {contest["total"]} 題的均猜期望 {sum(r["random"] * r["questions"] for r in contest["editions"]) / contest["total"]:.4%}，逐題為 1/K。沒有讀取封存題幹、選項、命盤及正解。金銀分母與題庫表面基準留待第 5 階段一次評估。""",
        "## 重現與版本",
        f"""[研究紀錄](../experiments/forking_paths_ledger.jsonl) 第一階段 {len(ids)} 項登記全部結案，其中附加年度及兩項職業任務合共 3 項。各基準梯級屬預先固定的描述，未就各梯級挑選最有利的檢定。五項同盤或時刻統計一併校正。修正過均勻機率平手的命中率，已逐欄驗證其餘數值不變。""",
        f"""[分區清單](../data/discovery/manifest_sha256.json) 的 SHA-256 為 {digest}。[來源、授權與欄位](../data/discovery/README.md)。原始資料目錄、開放區時外檔、最終保留檔均依權限隔離。權限與摘要能偵測流程違規，無法限制能任意改寫程式的系統管理員。""",
        "依序以 scripts/fetch_data.py --discovery、scripts/prepare_discovery.py、scripts/run_baselines.py、scripts/audit_controls.py、scripts/audit_parser.py、scripts/bootstrap_baselines.py、scripts/seal_discovery.py、scripts/report_stage1.py 執行。命令以 Python 3.12 執行，固定 OPENBLAS_NUM_THREADS、OMP_NUM_THREADS、MKL_NUM_THREADS 為 1。已有封存的工作區使用 scripts/seal_discovery.py --verify。來源有更新時須回到匹配雜湊的版本，禁止重算後調整驗收分母。",
    ]
    path = ROOT / "reports/stage1_track0_and_ceiling.md"
    path.write_text("\n\n".join(out) + "\n")
    print("驗收報告", len(ids), digest)


if __name__ == "__main__":
    report()
