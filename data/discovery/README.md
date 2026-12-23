# 發現區的匿名資料

每份清單紀錄來源清洗、分組、各窗筆數與檔案 SHA-256。Parquet 只包含前段，用於初始訓練與四個向前驗證窗。最後兩段均不進 Git，由第一階段的分割程式另行封裝。連續年份、賽事、母事件、地震配對不跨窗。CURA 原表不重製，包含出生時刻與職業的逐筆檔留在本機。這些資料依各原來源條款使用。

|鍵|含義|可用時點|
|---|---|---|
|uid|資料庫內的匿名人或事件鍵|只供分組，不作特徵|
|block、fold|不拆分時間單元及外窗。初訓為 −1|只供切分|
|date、ts|本地日期八位數、UTC 的 Unix 秒|命理或事件時點|
|sex、region、multi|性別代碼 1 男 2 女 0 未知，來源內地區代碼、多國籍旗標|人物截面，Wikidata 的 P27 不保證為出生時國籍|
|offset、lat、lon|標準時相對 UTC 分鐘，緯度與東經度|原始時地，CURA 為地區首府，聯賽為通常主場|
|home、away、league、season|匿名主客隊、聯賽代碼與起始年份|開賽前|
|opening、closing、同名前綴加 draw|三向去水後主勝或和局機率|各自報價時點，沒有逐筆開盤時間|
|home_goals、away_goals、y|賽果與依任務定義的目標|只供標籤或核驗|
|ref、ms、magnitude|地震同月配對參照秒、共同毫秒、原始震級|只供設計與核驗，風險集展開後不作特徵|
|lag、momentum、volatility|上個交易日報酬及前二十日均值與標準差|決議日開盤前|

資料來源包括 [Wikidata](https://query.wikidata.org/)、[CURA](http://cura.free.fr/gauq/17archg.html)、[東亞公開人物](https://huggingface.co/datasets/shunshi-ai/east-asian-celebrity-bazi)、[英格蘭賽事與市場平均](https://www.football-data.co.uk/englandm.php)、[近期球場](https://github.com/f-a24/england-football-map)、[歷史球場](https://github.com/joepavitt/footballmap)、[USGS](https://earthquake.usgs.gov/fdsnws/event/1/)、[Fed](https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm)、[FRED](https://fred.stlouisfed.org/series/SP500) 及 [Polymarket](https://docs.polymarket.com/)。各 URL 及下載雜湊見 configs 同名檔。WDQS 清單對去識別、排序後的內容計算雜湊。即時更新的服務若無法重現舊快照，流程會停止並報告差異，不能以新值替換舊實驗。

補充年度檔的 event_year 是觀察年，age 是當年元旦足歲。職稱檔的 role 是依 [職稱清單](../../configs/occupation_plan.json) 順序從 0 到 9 的類別。它與 y 都是結果欄。offsets 目錄只保存發現區以既往資料估算的普通機率，p0 為二元基準，role_ 前綴為多項機率。職稱初訓窗的冷啟動列維持均勻，外窗才計驗證損失。

Polymarket 的 ts 是預定截止前 24 小時，created、opened、scheduled、settled 為建立、可下單、預定截止與實際結算的 UTC 秒。quote_time 和 resolution 為報價桶起點與跨度，quote 是在 ts 之前已可讀的價格。settled 只用於確認訓練資料當時已可取得結果。parent 只限母事件群組。市場沒有可核實的單一現場座標。
