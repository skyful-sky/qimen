# 奇門實證研究

從真實公開資料檢驗傳統術數，將排盤一致性、預測增益、證據不足與統計等效分開處理。以一般人口模型或即時市場機率為基準，先登記研究設計，再看樣本外結果。所有說明以繁體中文撰寫。

- [目前進度](PROGRESS.md) · [機器可讀狀態](state/PROJECT_STATE.json) · [研究規約](AGENTS.md)
- [命理消融、天紀與飛星、神煞排名](reports/stage2_natal_ablation_and_shensha_ranking.md) · [命理特徵表](data/features/README.md)
- [一般統計基準與同盤一致性](reports/stage1_track0_and_ceiling.md)
- [排盤與競賽來源稽核](reports/stage0_engine_and_vault_audit.md) · [資料欄位及來源](data/discovery/README.md)
- [公開抽樣規則](configs/zone1_design.json) · [時間向前與推斷方案](configs/validation_plan.json) · [實驗登記](experiments/forking_paths_ledger.jsonl)

## 本機檢查

請使用 Git 複製倉庫，實驗紀錄鏈需要可驗證的提交編號。研究環境為 Linux、Python 3.12、Node.js 24。以下指令在倉庫根目錄執行。測試只在本機運行。

~~~bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -c configs/python312.constraints.txt -e '.[test,data,engines,research]'
export OPENBLAS_NUM_THREADS=1 MKL_NUM_THREADS=1 OMP_NUM_THREADS=1
python -m pytest -q
~~~

未下載第三方附件時，少量引擎整合測試會顯示跳過。需要完成引擎差分時執行以下指令。來源清單只容許指定的小型程式、地點資料及講義，不含生成式解讀庫或競賽正解。

~~~bash
npm ci --ignore-scripts
python scripts/fetch_data.py
python scripts/fetch_data.py --offline
python -m pytest -q
~~~

## 公開與隔離資料

在已完成第一階段封裝的 Git 複本中，可單獨校驗已公開的原始分割索引、樣本數和處理後檔案，再用固定的樣本外預測重算每個二元指標。此路徑不需下載原始來源。

~~~bash
python scripts/fetch_data.py --offline --discovery
python scripts/verify_public.py
python scripts/audit_repository.py
~~~

版本庫附可分發的匿名發現區 Parquet、逐筆普通機率、每來源的清洗報告及內容摘要。受授權限制的 CURA 原表只留在保管工作區。另有開放區時外確認與終期兩段，後者須與競賽封存檔一同在第五階段一次核驗。不能將缺失的條目補成已解封資料。

資料源獨立訓練及校準。Wikidata 有精度、元旦及重複篩選，仍有知名人物與國籍變化的選擇偏差。主場位置不一定反映臨時改場，預測市場的正式結算時間不等於事件首次公開時間。這些限制影響可外推的範圍。
