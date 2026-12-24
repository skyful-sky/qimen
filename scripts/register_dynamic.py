"""全數條件和負控制在執行前登記，重複登記即拒絕。"""

import json

from qimen_lab.data.splits import DYNAMIC, ROOT
from qimen_lab.dynamic.catalog import SCHOOLS, table
from qimen_lab.dynamic.matrix import modes
from qimen_lab.dynamic.telemetry import TYPES
from qimen_lab.ledger import append_event, read_events


def design():
    out = {}
    tags = {
        "standard": "標準時，時家拆補、日家、六壬中氣、時間卦與納甲",
        "zhirun": "時家置閏",
        "maoshan": "茅山滿五日換元",
        "yin": "陰盤四數定局",
        "minute": "以刻局取代時家",
        "jieqi": "六壬以節換將",
        "number": "兩數卦及相應納甲",
        "apparent": "有地點者採視太陽時",
        "zi": "六壬與納甲晚子時提前換日",
        "minus24": "只將排盤錨點提早 24 小時",
        "opened": "按接受交易時刻排盤",
        "boundary": "排盤前後 15 分機率積分",
        "no-aux": "去除日家及納甲",
    }
    for name in DYNAMIC:
        candidates = [
            "zhirun",
            "maoshan",
            "jieqi",
            "minus24",
            "opened" if name == "market" else "apparent",
        ]
        trials = {f"R1-{k}": "固定方向零擬合 " + k for k in SCHOOLS}
        trials["R1-Minute"] = "固定方向刻家時干與分干對比"
        trials.update({f"R2-{k}": "僅擬合單一學派的群組偏移 " + k for k in SCHOOLS})
        trials.update(
            {
                "R2-" + k: tags[k] + "，標準模型另驗 1,000 次同層時間移位"
                if k == "standard"
                else tags[k]
                for k in [*modes(name), "no-aux"]
            }
        )
        trials.update(
            {
                "R2-nested": "三內窗選擇後的四外窗評分",
                "R2-KO": "折內成對置換替身與時間塊自助剪枝",
                "R3-sky": "物理星曆、原始周期與普通資料 LightGBM",
            }
        )
        pairs = {}
        for k in TYPES[name]:
            for base in ["T0", "R2"]:
                trials[f"ENV-{k}-{base}"] = (
                    f"隔離量測 {k} 加到 {base} 的完整來源技能相對普通模型，另報觀測子集"
                )
            pairs["INC-" + k] = ["ENV-" + k + "-R2", "R2-standard"]
            trials["INC-" + k] = f"僅量測 {k} 對標準 R2 的成對增量與同層量測置換"
        units = {
            k: [r.rule_id for r in table().rules if r.family == k]
            for k in table().count
        }
        for key, ids in units.items():
            trials["UNIT-" + key] = (
                f"單步偏移排名 {ids[0]} 至 {ids[-1]}，共 {len(ids)} 個分立檢定"
            )
        out[name] = dict(
            fixed=SCHOOLS,
            active=list(table().count),
            candidates=candidates,
            pairs=pairs,
            units=units,
            trials=trials,
        )
    return out


def register():
    ledger = ROOT / "experiments/forking_paths_ledger.jsonl"
    path = ROOT / "configs/dynamic_trials.json"
    if path.exists() or any(
        r["exp_id"].startswith("G2B-M-") for r in read_events(ledger)
    ):
        raise ValueError("已登記")
    entries = design()
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n")
    for name, d in entries.items():
        for trial, hypothesis in d["trials"].items():
            append_event(
                ledger,
                f"G2B-M-{name}-{trial}",
                trial.split("-")[0],
                hypothesis
                + "。依 dynamic_design、telemetry_plan、learning_plan 及 dynamic_trials v1。",
                name + " 發現四外窗三內窗，固定後時外一次",
                "register",
            )
    print("已登記批次", sum(len(v["trials"]) for v in entries.values()))


if __name__ == "__main__":
    register()
