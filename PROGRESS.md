# 研究進度

## Stage 0 · 建置與盲化

G0 待驗。2026-12-23 UTC 確認私人遠端為空、預設分支 main。實際平台為 Windows，獨立 CPython 3.12.12 環境，Node 24.22.3。原沙箱 Git 回報 `Could not resolve host: github.com`，允許連線後複製成功。

目前禁止讀取答案。題庫尚未建立，研究試驗 0 項。下一步依序核實來源、比較曆法及各排盤引擎、封裝競賽資料並驗收。

### 來源鎖定

- 已推送初始規約。核對 127 份來源，共 3,888,506 位元組，見 [來源說明與盲化事件](reports/source_provenance.md)。第一屆 9 題不納入主要盲測。未查閱封存檔。
- 已改用獨立 CPython 3.11.14 以支援 sxtwl。3.12 建置 2.0.6 時報錯 `Microsoft Visual C++ 14.0 or greater is required`。PyPI kinqimen 在套件匯入時回報 `ModuleNotFoundError: No module named 'config'`，改用已鎖定的上游 Git 程式。
- 以 `python scripts/fetch_data.py --contest` 在首次封裝前取得全部來源，以 `--offline` 核對。之後省略 `--contest`，僅取引擎。

### 預登記

G0 已登記 9 項工程比對，無預測試驗。登記前作過各引擎匯入、單盤示例及天紀完整性測試的安裝檢查，不當作事前實驗。

### 四柱與時區

BaziQA 有效欄位 117/117（116 筆完整及 1 筆三柱），tyme4py 同為 117/117。fate-bench 69/69，內含師傅明載四柱 3/3。兩份資料有重疊，不相加當作獨立樣本。2013 第四組不得補時。已通過重複與缺失民用時間、真太陽時、子時及跨時區節令測試。見 [機器結果](reports/pillars.json)。

### 紫微

[17,280 盤比對](reports/ziwei.json)全部一致，逐一核對 40 星落宮、命身主、局、十二長生、博士及大限。以每月十五日取樣，未宣稱涵蓋所有閏月。天紀首次執行 13/16，其餘缺 share.ts 或有 React 殘留。僅補依賴與排除顯示端後，[16/16 引擎回歸](reports/tianji.json)通過。來源清單增為 128 份。

### 雲端接續（2026-12-23 UTC）

- 自遠端 `ea509ca` 接續。Linux，CPython 3.12.14，Node 24.22.3，兩核心配額。已核對 128 份來源（3,892,094 位元組），四柱與 17,280 盤紫微差分重跑一致。原天紀驗證 `pan-integrity.test.ts` 出現 `subprocess.TimeoutExpired: timed out after 90 seconds`，另以同一判準延長獨立程序時限。日常測試上限仍為 180 秒。
- 官網 17 屆 30 頁成功，僅處理正文及核准附件。2025 年 6 月第 8 組題圖縮圖首次請求 `HTTP 503 Service Unavailable`，對應原圖可取。取得網頁不代表取得鍵值，金組須經後續直接比對。未解封。
- 主辦方資料只在來源處理程序內使用，移除頁首、頁尾、指令碼、樣式、導覽及隱藏區塊。繼續排除首屆。

### 定稿來源

逐條核對 17 講最終資料，26,289 條確定，剔除 48 條不確定。地點表 35,050 筆，241 地區。鎖定 146 份 Git 路徑與地點附件，詳見 [來源](reports/source_provenance.md)。尚無結果預測試驗。

### 天紀回歸、六壬及奇門

- 同一版本天紀回歸重跑 16/16。六壬依鎖定版九宗門用整數索引重寫，對 Git 版 8,640/8,640 課相符。另一實作 bazaar 的三傳 7,572 課相同。PyPI 版同結構 7,016 課，1,621 課三傳不同，3 課 IndexError 均算失敗。流派名稱另計，見 [分課體結果](reports/liuren.json)。
- [節氣交界比較](reports/qimen.json)採 2024 年 24 節氣前後各 15 分鐘。陰陽遁與局數同時吻合的拆補 48/48、置閏 28/48，另列局數、遁別及定局節氣差異。置閏有兩個版本，不以結果選校。
- 10 項工程比對已登記，尚無效度試驗。

### 梅花與納甲

- 384 個本卦及動爻組合、納甲 64 卦，專測 15 項，兩模組 115 個語句與 24 個分支全覆蓋。觀梅占原測試期望誤記五爻，合數 43 除六餘一，核為初爻動革之咸。未改演算法。
- `python -m pytest -q tests/test_yi.py --cov=qimen_lab.meihua --cov=qimen_lab.liuyao --cov-branch --cov-fail-under=100`。八卦方位或物象須由事前資料提供，不從事後文本還原。

### 官網蒐證與鍵值比對設計

- 兩個公開來源重疊 335 題，封裝期程式只回報總數，全部轉錄鍵相同。先檢查來源排版、資料鍵名及 OCR 無標籤共識摘要，登記 [逐題資格](configs/official_policy.json) 後才將圖像辨識與標籤比對。核對用 OCR 不屬預測模型。
- `forum.hkjfma.org/discuz/forum.php` 的 tid 32670、32957、33155 都回傳 HTTP 500。改用網頁時光機 2019 年原帖存檔，三者 HTTP 200。2014 帖缺完整鍵列。2019 年第 4 張統計圖首取 HTTP 503，稍後成功。官網月存檔 `/2025/08/`、`/2026/08/` 回傳 HTTP 404，改用資料頁及媒體 API。2025 年第 8 組縮圖重試已成功。
- 2025 年兩資料庫標記不同，官方媒體庫有直接附件。2026 年 8 月 8 日及 10 日的答案、名單公告各有對應影像。另查 2025 第十六屆場刊公告。

### 封裝預檢

- 17 屆官網共 47 份正文、存檔、媒體及場刊連結，4,301,738 位元組，已離線校驗。2025 年場刊外部站 HTTP 200，靜態檔只有讀取器殼層，不以內頁作證。2019、2020 的得獎及統計圖未取得完整可辨鍵列，維持銀組。2015 年有一題允許多個答案。官網鍵確認不以題目訓練分類器。
- 555 題中，預計封存 540 題、112 名命主。金組 345、保守金組 306、銀組 195、排除 15。已在無逐題輸出的預檢固定逐題判準及雙分母計分。2022、2023 全屆金組可計跳水分。

### G0 通過

[驗收報告](reports/stage0_engine_and_vault_audit.md)與[封存摘要](data/vault_sealed/manifest_sha256.json)已建立。三個檔案權限 000，含答案的原始資料目錄關閉。只核對檔案大小與權限，未讀取封存檔。11 項工程驗證結案，效度試驗 0 項。下一階段必須等本機測試、提交、推送及遠端核對後開始。

## Stage 1

G0 已核驗並推送，驗收提交 `6dc3abe58bc3dcb0f9505555cd6b051cc6e06a93`。

### 來源探測及預登記

- CURA HTTPS 回應 `503 upstream connect error or disconnect/reset before headers. reset reason: remote connection failure`。原址 HTTP 與時光機均 200。原表座標為地區首府，非精確產房；不得重製原表。g5.tig12.net 為 `ProxyError: Tunnel connection failed: 403 Forbidden`，archive.org/wayback/available 回應 503，astrology-and-science.com/g-data2.htm 回應 404。Astro-Databank 說明頁 HTTP 200 但僅有 `Checking your browser...`，不繞過、不大量擷取。
- Wikidata 初查 HTTP 200 但串流尾出現 SPARQL-QUERY 附錯誤堆疊，第二次 `ProtocolError: Connection broken: IncompleteRead(10 bytes read)`。改為有界日期及固定連接順序後取得完整 XML。只做欄位與筆數檢查，未用不完整內容。
- Metaculus `/api/questions/` 回應 404，改用 `/api/posts/` 回應 200，試查歷史共識為空。Polymarket CLOB `/prices-history` 回應 410 `CLOB price history has been retired`。新 API 沿用舊參數得到 400，使用 v2 的 tokenId 與 interval 後 200。兩個未確認路徑 ewenme/transfers/data/README.md 及 ewenme/football-stadiums/data/stadiums.csv 均 HTTP 404，沒有用作場地依據。
- 已登記 11 項基準與工程檢查。[設計](configs/zone1_design.json) 在取得研究樣本與擬合前鎖定。

### 公開資料擷取與命理清洗

- WDQS 已完整取得 1810–1919 的 110 份去識別結果，雙日期精度均為 11。144,408 個鍵中 2,722 筆衝突、259 筆年齡不符。1 月 1 日 4,497 筆，後九日日均 2,334.33，倍率 1.9265。剔除全部元旦及額外探測日 18,071 筆後餘 118,859 人。國籍代理未知 13、性別未知 7。
- CURA 6 卷排除 17 筆重印範例及 2 筆時地異常後有 15,906 筆，按標準時刻與地點合併並排除類別衝突，取共同年份 1817–1918 後 13,390 人。只允許工作區本機重建個別資料。東亞 2,284 人只擷取日期、性別、區域、匿名鍵與二元目標。
- 35 份聯賽檔 17,630 場，USGS 審核 17,693 震，FOMC 83 份聲明中 79 份確認美東下午二時及收盤。Polymarket 350 窗 10,778 候選，另查時點歷史報價中。未擬合模型，未讀取題庫。

### 時間分區與開放區檔案

- [時間與推斷預案](configs/validation_plan.json) 固定基準、時窗、等效界限及早停。六項來源已分出初訓與四個向前驗證窗、時外確認期、最後保留期。兩個後段均鎖為權限 000，最後保留期只能於 Stage 5 申領後使用。各分母見 [清單](data/discovery/manifests/)。
- 賽事核對比數與勝負，15,202 場有當季通常主場，2,428 場僅作非地理分析。20 場缺開盤平均。17,693 個地震配對同年、月、座標、UTC 時分秒和毫秒。參照時刻不構成無災標籤。四窗及內窗皆檢驗嚴格時間次序。
