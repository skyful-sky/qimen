# 來源與版本

確切修訂、檔案路徑、大小及 SHA-256 見 [來源清單](../configs/sources.lock.json)。僅在本機下載原始資料。原作者保留各自權利。

| 上游 | 用途與注意事項 |
|---|---|
| [BaziQA v2.3.0](https://github.com/ChenJiangxi/BaziQA/tree/v2.3.0) | 競賽結構、排盤與題目來源。略過 Celebrity50 |
| [fate-bench](https://github.com/shunshi-ai/fate-bench) | 核對原載四柱、案例、題組、來源與人類基線。彙整資料依 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) 署名，底層題目另有權利 |
| [香港青年術數家協會](https://hkjfma.org/) | 以主辦方公告與附件核實屆別、計分及來源 |
| [bazaar-of-fates](https://github.com/ChiShengChen/bazaar-of-fates) | 對讀各引擎實作與全域檢查程式 |
| [iztro](https://github.com/SylarLong/iztro) · [x-iztro](https://pypi.org/project/x-iztro/) · [天紀](https://github.com/Renhuai123/ziwei-doushu) | 紫微對照及流派回歸，未下載合成命書 |
| [kinliuren](https://github.com/kentang2017/kinliuren) · [kinqimen](https://github.com/kentang2017/kinqimen) | 六壬及奇門的上游版本依清單核驗。未將上游原始程式重新散布 |
| [mingyu](https://github.com/Brhiza/mingyu) | 調候及神煞表的格式核對，尚未對結果作篩選 |

## 盲化事件

建立來源索引時，BaziQA 首屆資料的自由文字來源欄含逐題鍵值並意外出現在工作終端。該屆 9 題一律標記為已暴露，排除於確認性分析，仍保留來源與資料完整性檢查。當時尚未訓練模型或建立封存檔。此後僅輸出核准欄位與總數。原始資料、自由文字來源欄和逐題答案均不得寫入報告。
