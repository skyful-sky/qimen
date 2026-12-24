"""只根據分區筆數登記。完整交互清單於訓練窗產生後另行逐一登記。"""

from qimen_lab.data.splits import NAMES
from qimen_lab.fusion.protocol import (
    LABELS,
    LEDGER,
    PLAN,
    PREREG,
    development,
    levels,
    require_phase,
)
from qimen_lab.ledger import append_many
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.execution import save
from qimen_lab.vault import ensure


def main():
    require_phase()
    ensure(not PREREG.exists(), "已登記")
    records = []
    config = {}
    for name in NAMES:
        d = with_offsets(name)
        n = len(development(name, d))
        mine = n >= PLAN["mining"]["minimum_rows"]
        models = [k for k in LABELS if mine or k in ("R4-Stack", "R4-Gated")]
        spec = {
            "initial_n": n,
            "mining": mine,
            "inputs": levels(name),
            "models": models,
        }
        labels = {"AUDIT": "檢查誤差相關、事前方向與事後可解釋率、固定覆蓋曲線"}
        if mine:
            labels["MINE"] = "訓練初段提取 FAST 欄位對及淺樹路徑，只取 Y-P0"
        labels.update({k: LABELS[k] for k in models})
        for k, text in labels.items():
            records.append(
                (
                    f"G2C-{name}-{k}",
                    "R4",
                    text + "。按 fusion_plan v1。",
                    name + (" 初始訓練" if k == "MINE" else " 四折前推"),
                    "register",
                    {},
                )
            )
        config[name] = spec
    append_many(LEDGER, records)
    save(PREREG, config)
    print(
        "已登記",
        len(records),
        "批，適用採礦",
        sum(v["mining"] for v in config.values()),
    )


if __name__ == "__main__":
    main()
