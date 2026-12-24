# 歷史環境量測

本目錄沒有比數、結果、人物、事件序號或判語。時序索引與主場格點關係見 [來源鎖檔](../../configs/telemetry.lock.json)。使用 [預登記規約](../../configs/telemetry_plan.json)。禁止併入一般特徵、殘差探勘及前瞻部署。

- [Open-Meteo 歷史天氣](https://open-meteo.com/en/docs/historical-weather-api) 提供 ECMWF ERA5 再分析，採 CC BY 4.0，僅用於非商業研究。透過真實主場座標以 land 選格，停用高度降尺度。以其中一個原始座標下載同格全段後再核對格點。weather.parquet 的各欄是來源鎖檔中從零開始的格點索引。每一列由 UTC 起點逐時向前。由低至高五個位元為三小時氣壓急降、急升、逐時風速急升、強風、逐時降水。255 是無法計算，不能視為零。位元以外沒有保留原數值。檔案雜湊核對的是剔除伺服器運算耗時後的回應，並另核對衍生表的位元組。
- [GFZ 地磁行星指數 Kp](https://doi.org/10.5880/Kp.0001) 採 CC BY 4.0。Matzka 等人，2021，[Space Weather](https://doi.org/10.1029/2020SW002641)。kp.parquet 每三小時一格，只取正式值，存 Kp 的三倍整數。擷取期間和縮放後位元組的摘要固定，後續月份延長不會改寫。沒有取用太陽黑子數或其他伴生欄位。
- 以 python scripts/fetch_telemetry.py 重建。已有快取可加 --offline。重建會檢查來源摘要，上游修訂時拒絕覆寫。執行 python scripts/audit_telemetry.py 可只依已發布的衍生表核對匹配數。逐時重建與實際發布有延遲，兩種量測都只作獨立歷史消融。
