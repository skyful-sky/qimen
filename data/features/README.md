# 發現區特徵及折外預測

## 命理欄位

標準盤依出生日期、性別及事前觀察年去重，同一日期可能有多位受試者。每個人仍保有自己的普通協變量、結果和抽樣權重。日期級資料無法定位到真實時辰，以下索引把同一組假設盤還原到正確人列。

|後綴|一列代表|還原方法|
|---|---|---|
|_atlas.parquet|一組去重條件|帶符號的 8 位整數，除以 24 還原等權平均。規則順序及方向見[條件表](../../configs/natal_rules.json)|
|_sky.parquet|同序的物理對照|119 個單精度欄，含黃經、日月相位與角距的一二階正弦餘弦，以及原始年月日序數。無未知時刻的高度角或時柱|
|_index.parquet|一個發現區觀察|依原表順序，以 key 作從 0 起的整數位置索引|
|../oof/*.parquet|一個外窗觀察|依全部發現區資料中 fold 大於或等於 0 的原順序。T0 為普通基準，各模型欄為事件機率|

區分兩種取期望的次序。可學模型在盤面條件平均後做偏移推論。古法對每個完整盤的固定分數轉機率後才取平均，不能只用平均表反推。時界擾動的預測也先取各盤機率。重建這兩者需另跑排盤腳本。

公開矩陣可用以下指令查核。CURA 只提供聚合檢查與模型參數，原始時間列、逐人盤和逐人預測均保留於受限環境。

~~~bash
python scripts/verify_natal_tables.py
python scripts/verify_oot_receipts.py natal
python scripts/verify_rule_ledger.py natal
~~~

以下範例只載入發現區，核對位置後按批取用，避免一次展開所有重複列。

~~~python
import numpy as np
import pandas as pd
from qimen_lab.data.splits import load

name = "wikidata"
d = load(name)
index = pd.read_parquet(f"data/features/{name}_index.parquet").key.to_numpy()
atlas = pd.read_parquet(f"data/features/{name}_atlas.parquet")
assert len(d) == len(index)
for start in range(0, len(d), 4096):
    keys = index[start : start + 4096]
    x = atlas.iloc[keys].to_numpy(dtype=np.float32) / 24
    assert np.all(abs(x) <= 1)
~~~

## 解讀界限

- 命理特徵只用匿名數值與盤面索引。職業為資料庫內的選擇性收錄，不能套用為所有人口的就業基準。
- 時外評分只發行統計與預測摘要，無法從聚合數字重新建立逐例分布。指令可核驗版本、事前設定及保管鏈，無權重擬或重看保留標籤。
- 甲子循環、出生世代和季節相關。必須同時對普通模型與同層置換評分。逐欄技能分數取決於指定懲罰與任務，排名不構成個人診斷。
