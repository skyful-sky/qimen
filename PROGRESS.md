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
