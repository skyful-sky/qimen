"""在第一折驗證之前結束全部候選篩選。寫下凍結條件，逐項登記後才容許執行前推評分。"""

import json

from qimen_lab.data.splits import NAMES
from qimen_lab.fusion.mining import mine
from qimen_lab.fusion.protocol import (
    LEDGER,
    PREREG,
    PROPOSALS,
    check_registered,
    design,
    development,
    require_phase,
)
from qimen_lab.ledger import append_many
from qimen_lab.research.controls import with_offsets
from qimen_lab.research.custody import require_pushed
from qimen_lab.research.execution import save
from qimen_lab.vault import ensure


def main():
    require_phase()
    require_pushed()
    ensure(not PROPOSALS.exists(), "不可重新探勘")
    plan = json.loads(PREREG.read_bytes())
    check_registered(f"G2C-{n}-MINE" for n in NAMES if plan[n]["mining"])
    results = {}
    ledger = []
    for name in NAMES:
        if not plan[name]["mining"]:
            continue
        d = with_offsets(name)
        idx = development(name, d)
        train = d.iloc[idx]
        ensure(
            len(train) == plan[name]["initial_n"]
            and train.block.max() < d[d.fold >= 0].block.min(),
            "發掘窗口錯誤",
        )
        if name == "market":
            ensure(train.settled.max() < d[d.fold >= 0].ts.min(), "使用未結算資訊")
        x = design(name, d)[idx]
        spec = mine(name, x, train.y.to_numpy(), train.p0.to_numpy())
        spec["last_block"] = int(train.block.max())
        for rule in spec["rules"]:
            ledger.append(
                (
                    f"G2C-{name}-" + rule["rule_id"],
                    "R4",
                    rule["school"]
                    + " "
                    + rule["condition"]
                    + "。固定早期殘差方向，含支撐不足及重複項。",
                    name + " 前推四折及終期複驗",
                    "register",
                    {},
                )
            )
        print(name, len(x), len(spec["rules"]), flush=True)
        results[name] = spec
    ensure(len(ledger) == len({e[0] for e in ledger}), "重複識別碼")
    save(PROPOSALS, results)
    append_many(LEDGER, ledger)
    print("候選全部入冊", len(ledger))


if __name__ == "__main__":
    main()
