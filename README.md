# 奇門實證研究

[終期實證白皮書](reports/FINAL_EMPIRICAL_WHITE_PAPER.md) · [正式收據](reports/gate3_vault_receipt.json) · [研究進度](PROGRESS.md) · [機器可讀狀態](state/PROJECT_STATE.json)

本研究以普通人口統計、歷史資訊或市場機率作基準，檢驗八字、紫微、奇門、六壬、梅花、六爻、星曆及組合模型能否在未見資料上降低預測損失。所有候選均在正式評分前鎖定。

## 終期結論

**沒有模型或規則同時通過校正與負控制要求。生產方法維持 T0。** 這個結果限於實際測試的資料、規則與時段。

| 檢查 | 結果 |
|---|---|
| 全球算命師大賽 | 金組 101/345，保守金組 87/306，銀組 41/195，全集 142/540。解析 13 題，嚴格映射 0 題，術數機率改變 0 題。得分來自詞面或均勻回退，無法估計映射子集表現 |
| 外部終期 | 原九來源 49,404 列，30 項生命任務 26,208 列。同一人或事件可跨任務重複。35 項任務每一列都可以同時找到正反兩種方向的解釋 |
| 24,872 個登記位置 | 實測 23,009 項。10,955 項通過 ±0.002 BSS 等效，2,410 項同值，9,644 項未定。另 1,863 個資料不足位置保留在校正分母 |

[全部模型及區間](reports/terminal/models.md) · [逐屆原始分與跳水分](reports/terminal/editions.tsv) · [雙向解釋](reports/terminal/directions.md) · [神煞與規則](reports/terminal/rules.md) · [共識覆蓋曲線](reports/terminal/selective.md) · [完整檢定索引](reports/terminal/family.parquet)

## 前瞻盲測

[目前榜單](predictions/PROSPECTIVE_LEADERBOARD.md) · [首批存證](predictions/prospective/20261227T092021Z.jsonl) · [上線驗收](reports/gate4_readiness.md) · [工作流](.github/workflows/prospective_oracle.yml)

2026 年 12 月 27 日 09:20:21 UTC 發表第一批 22 筆，涵蓋 10 場英超和 12 個不同母題的二元市場。每筆均提前 72 至 168 小時鎖定當時可見機率。生產機率等於 T0，術數增量全部棄權。未結算時不計分。提前報價的校準和歷史終期分開報告。

每週二、五 UTC 02:37 批次核對公開賽程、Polymarket、Metaculus 與主辦方公告。只有新增預測或結算才發表。首行連接 G3 收據，批次間延續 SHA-256 鏈。只需 Linux、Python 3.12 和系統時區資料即可重核，第二個指令會連線試算，但不寫檔。

~~~bash
python -I -S -B scripts/prospective_predict_and_score.py --verify
python -I -S -B scripts/prospective_predict_and_score.py --dry-run
~~~

## 研究路徑

1. [排盤及競賽來源](reports/stage0_engine_and_vault_audit.md)和[研究規約](AGENTS.md)界定有效樣本與資料隔離。
2. [T0 與同盤一致性](reports/stage1_track0_and_ceiling.md)、[來源及欄位](data/discovery/README.md)、[抽樣規則](configs/zone1_design.json)與[時間驗證](configs/validation_plan.json)記錄一般基準。
3. [命理消融與神煞排名](reports/stage2_natal_ablation_and_shensha_ranking.md)、[命理特徵](data/features/README.md)與[動態時刻及客觀外應](reports/stage3_horary_timestamp_benchmark.md)分別檢查各派。
4. [融合與殘差規則](reports/stage4_fusion_and_new_rules.md)、[生命任務及題幹](reports/stage4_5_domain_and_stem_bridge.md)與[各任務消融](reports/expansion/audit_tables.md)記錄開放區的探索與確認。受控模板的支援率不能用來推估大賽實際覆蓋率。
5. [實驗登記鏈](experiments/forking_paths_ledger.jsonl)、[G2-C 凍結清單](configs/frozen_models_manifest.json)、[終期預案](configs/terminal_plan.json)、[附錄預先規約](audit/MEASUREMENT.md)及[獨立複核](reports/terminal/independent.json)串連 4,306 組事前登記與結案、一次性申領及統計校正。

## 本機檢查

請使用完整 Git 歷史複製倉庫，實驗紀錄鏈及硬凍結核驗需要可驗證的提交編號。研究環境為 Linux、Python 3.12、Node.js 24。以下指令在倉庫根目錄執行。測試只在本機運行。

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

## 複核已發布的終期結果

完整 Git 歷史與研究依賴安裝妥當後即可驗證。以下核算只使用版本庫中的公開資料，無須擷取題目、答案或個人保留資料。

~~~bash
python -m audit.results
python -m audit.tables --check
python -m audit.plot --check
python -m audit.exhibits --check
python scripts/audit_repository.py
~~~

`unseal_count = 1`。唯一的終期資格已用完，所有受限保管檔重新鎖定。請勿重跑解封程式、重設申領或依終期結果調整模型。舊階段報告記錄的是當時狀態。G2-C 的解封前檢查只適用於歷史暫停版本。

- 凍結清單 SHA-256 為 `3a803c51270e9cd4c8def8ecb52b3238676c6c5adeeaa830c59c2ef0c1d4a227`。
- 收據 SHA-256 為 `763d4d8c732bd817d1e85b0e52d78d86100f079524839ddc11866de226e67613`。

資料包含公眾人物、職業檔及已選入的市場與事件，分布與一般人口可能差距很大。受限原表、競賽明文及終期逐人預測均不入庫。公開複本可驗證承諾、統計摘要和校正，無法重建受限原始資料。研究結果不得用於醫療、法律、投資、災害預警或個人決策。
