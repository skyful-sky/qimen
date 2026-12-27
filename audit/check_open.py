"""僅用原發現區的固定抽樣，核對 G2-C 介面承諾與觀測程式。無任何模型擬合。"""

import gc

import numpy as np

from qimen_lab.data.splits import NAMES, ROOT, load
from qimen_lab.expansion.custody import forecast
from qimen_lab.expansion.evaluation import evaluate
from qimen_lab.expansion.execution import output, pack, read
from qimen_lab.expansion.partition import active, discovery
from qimen_lab.research.custody import read_json
from qimen_lab.terminal.open_eval import evaluate_open
from qimen_lab.vault import ensure

from .observe import Recorder


def main():
    refs = read_json(ROOT / "reports/expansion/terminal_checks.json")["checks"]
    observer = Recorder()
    with observer.observe():
        for name in NAMES:
            full = load(name)
            d = full.iloc[
                np.linspace(0, len(full) - 1, min(50, len(full)), dtype=int)
            ].reset_index(drop=True)
            stamps = []
            r = evaluate_open(name, d, stamps.append)
            ensure(
                len(stamps) == 1
                and stamps[0]["prediction_sha256"] == refs[name]["stamp"]
                and r["prediction_sha256"] == refs[name]["stamp"],
                "原來源盲預測重算有異",
            )
            ensure(
                observer.directions[name]["All"]["n"] == r["baseline"]["n"],
                "原來源觀測數錯配",
            )
            print(name, "介面吻合", flush=True)
            gc.collect()
        for name in active():
            data = discovery(name).iloc[:32].copy()
            y = data.pop("y")
            t, args, stamp = forecast(name, data, read(output(name, "model")))
            ensure(stamp == refs[name]["stamp"], "生命事件盲預測重算有異")
            t.frame = t.frame.assign(y=y)
            r = evaluate(t, *args)
            ensure(
                r["prediction_sha256"] == stamp
                and observer.directions[name]["All"]["n"] == len(y),
                "生命任務觀測數錯配",
            )
    ensure(
        not observer.errors and not observer.panels and len(observer.directions) == 39,
        "附錄縮減有異",
    )
    ensure(len(pack(observer.directions)) < 1_000_000, "附錄超限")
    print("發現區既有 39 個介面與方向統計吻合")


if __name__ == "__main__":
    main()
