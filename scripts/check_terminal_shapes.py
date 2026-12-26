"""僅用發現區原列驗證終期模型介面。禁止顯示此次抽樣效度或讀取保留段。"""

import numpy as np

from qimen_lab.data.splits import NAMES, load
from qimen_lab.terminal import PLAN
from qimen_lab.terminal.open_eval import evaluate_open
from qimen_lab.vault import ensure


def validate():
    total = 0
    checks = {}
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
        checks[name] = dict(
            n=len(sample), count=models + rules, stamp=marks[0]["prediction_sha256"]
        )
    ensure(total == PLAN["original"]["terminal_tests"], "既有終期名冊不符")
    from qimen_lab.expansion.custody import rehearse
    from qimen_lab.expansion.partition import active
    from qimen_lab.expansion.protocol import count, registered

    live = set(active())
    reserve = 0
    for name, spec in registered().items():
        ensure(count(spec) == PLAN["life_tests"][name], "新增終期名冊錯誤")
        if name in live:
            mark = rehearse(name)
            ensure(len(mark) == 64, "新增終期介面錯誤")
            total += count(spec)
            checks[name] = dict(n=32, count=count(spec), stamp=mark)
        else:
            reserve += count(spec)
            checks[name] = dict(n=0, count=count(spec), stamp=None)
    ensure(total + reserve == PLAN["terminal_tests"], "終期分母有異")
    from qimen_lab.expansion.coverage import record
    from qimen_lab.expansion.protocol import REPORT

    record(
        REPORT / "terminal_checks.json",
        dict(
            scope="僅以發現區檢核終期介面，沒有開啟保留結果或輸出重代入成績。",
            tested=total,
            reserve=reserve,
            total=total + reserve,
            checks=checks,
        ),
    )
    print("全來源介面檢查完成", total, "保留缺額", reserve)


if __name__ == "__main__":
    validate()
