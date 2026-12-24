"""僅用發現區原列驗證終期模型介面。禁止顯示此次抽樣效度或讀取保留段。"""

import numpy as np

from qimen_lab.data.splits import NAMES, load
from qimen_lab.terminal import PLAN
from qimen_lab.terminal.open_eval import evaluate_open
from qimen_lab.vault import ensure


def validate():
    total = 0
    for name in NAMES:
        d = load(name)
        sample = d.iloc[
            np.linspace(0, len(d) - 1, min(50, len(d)), dtype=int)
        ].reset_index(drop=True)
        marks = []
        r = evaluate_open(name, sample, marks.append)
        ensure(
            len(marks) == 1 and marks[0]["prediction_sha256"] == r["prediction_sha256"],
            "摘要對位失敗",
        )
        models, rules = len(r["models"]), len(r["rules"])
        print(name, "模型對比", models, "逐項對比", rules, flush=True)
        total += models + rules
    ensure(total == PLAN["terminal_tests"], "終期測試數有異")
    print("全來源介面檢查完成", total)


if __name__ == "__main__":
    validate()
