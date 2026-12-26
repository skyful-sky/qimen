"""在接入新領域前固定零樣本映射、終期介面及核算分母。"""

import json

from qimen_lab.data.common import ROOT
from qimen_lab.expansion.partition import guard
from qimen_lab.expansion.protocol import FREEZE, LEDGER, registered
from qimen_lab.ledger import append_many
from qimen_lab.vault import ensure


def register():
    guard()
    ensure(not FREEZE.exists(), "過了預鎖期限")
    plan = json.loads((ROOT / "configs/domain_bridge.json").read_bytes())
    trials = [
        (
            "G45-MAP",
            "G45",
            "新增 T0 與各路線的去識別事件轉移、條件似然與支援率",
            "Zone 1 發現區實際記錄與非競賽語法",
            "register",
            {},
        )
    ]
    for tag in plan["methods"]:
        name = "Life-" + tag
        trials.append(
            (
                "G2C-Bridge-" + name,
                "G2C-Bridge",
                name + " 零樣本事件投影與四分區單次統計",
                "非題庫詞組與發現區函式驗證，實際分數限 G3",
                "register",
                {},
            )
        )
    for name in registered():
        trials.append(
            (
                "G2C-Final-" + name,
                "G2C-Final",
                name + " 終期名冊、模型及逐條檢定介面",
                "僅用發現區事前驗證，終期另出收據",
                "register",
                {},
            )
        )
    append_many(LEDGER, trials)


if __name__ == "__main__":
    register()
