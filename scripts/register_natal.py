"""只建立事前假設及啟動紀錄。重複執行時拒絕改寫既有紀錄。"""

import json
from qimen_lab.data.splits import ROOT, NATAL
from qimen_lab.natal.catalog import SCHOOLS
from qimen_lab.natal.matrix import table
from qimen_lab.ledger import append_event, read_events


def design():
    out = {}
    for name in NATAL:
        fixed = {a: g for a, g in SCHOOLS.items() if a != "Qimen" or name == "cura"}
        fixed["Shensha"] = ["SS", "YS"]
        candidates = (
            ["apparent", "zi", "boundary", "leap", "no-SS"]
            if name == "cura"
            else ["leap", "no-SS", "no-aux"]
        )
        active = [
            k
            for k in table().count
            if (k not in ("YS", "DY") or name == "annual")
            and (k != "QM" or name == "cura")
        ]
        trials = {"R1-" + a: "固定無擬合 " + a for a in fixed}
        trials.update({"R2-" + a: "單一學派固定偏移稀疏群組模型 " + a for a in fixed})
        trials["R2-standard"] = "全部適用判準，標準時、午夜換日與閏月分段"
        desc = {
            "apparent": "真太陽時",
            "zi": "晚子 23 時換日",
            "boundary": "前後十五分鐘機率積分",
            "leap": "閏月歸本月",
            "no-SS": "剔除本命與年度神煞",
            "no-aux": "去除三合輔煞及天紀講義附加條件",
        }
        for var in dict.fromkeys(candidates + ["no-aux"]):
            trials["R2-" + var] = desc[var] + "，僅改此項"
        trials.update(
            {
                "R2-nested": "折內選擇，折外預測",
                "R2-KO": "折內選擇後成對替身與時間塊自助剪枝",
                "R3-sky": "僅普通、物理星曆與週期 LightGBM",
                "H2H-Tianji": "同批人天紀對飛星之偏移模型直接比較",
                "H2H-classic": "同批人天紀對飛星之零擬合比較",
            }
        )
        units = {k: [r.rule_id for r in table().rules if r.family == k] for k in active}
        for family, ids in units.items():
            trials["UNIT-" + family] = (
                f"固定單步偏移排名 {ids[0]} 至 {ids[-1]}，全數 {len(ids)} 個分立檢定"
            )
        out[name] = dict(
            fixed=fixed,
            candidates=candidates,
            active=active,
            units=units,
            trials=trials,
        )
    return out


def register():
    ledger = ROOT / "experiments/forking_paths_ledger.jsonl"
    path = ROOT / "configs/natal_trials.json"
    entries = design()
    if path.exists() or any(
        r["exp_id"].startswith("G2A-M-") for r in read_events(ledger)
    ):
        raise ValueError("已完成登記")
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n")
    for name, d in entries.items():
        for trial, hypothesis in d["trials"].items():
            append_event(
                ledger,
                f"G2A-M-{name}-{trial}",
                trial.split("-")[0],
                hypothesis + "。依 learning_plan v1 與 natal_trials 核定欄位。",
                name + " 發現四外窗三內窗，固定後時外一次",
                "register",
            )


if __name__ == "__main__":
    register()
