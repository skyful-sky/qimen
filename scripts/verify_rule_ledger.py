"""核對批次登記、逐條子紀錄、時外報告及凍結前後的 Git 順序。"""

import argparse
import json
from qimen_lab.data.common import ROOT
from qimen_lab.ledger import read_events
from qimen_lab.research.custody import STAGES, read_json
from qimen_lab.research.summary import result_set
from qimen_lab.vault import ensure


def verify(stage):
    prefix = "G2A" if stage == "natal" else "G2B"
    plan = read_json(ROOT / f"configs/{stage}_trials.json")
    ledger = read_events(ROOT / "experiments/forking_paths_ledger.jsonl")
    batches = {e["exp_id"]: e for e in ledger if e["exp_id"].startswith(prefix + "-M-")}
    expected = {}
    for source, t in plan.items():
        for family, conditions in t["units"].items():
            uid = f"{prefix}-M-{source}-UNIT-{family}"
            ensure(batches[uid]["event"] == "close", "逐項比較沒有結案")
            for code in conditions:
                expected[uid + "/" + code] = (source, code)
    n, a = result_set(stage, "oof")
    _, b = result_set(stage, "oot")
    seen = set()
    records = ROOT / f"experiments/{stage}_rule_outcomes.jsonl"
    for row in records.read_bytes().splitlines():
        obj = json.loads(row)
        uid = obj["exp_id"]
        ensure(uid in expected and uid not in seen, "條件未登記或重複")
        seen.add(uid)
        name, code = expected[uid]
        ref = a[name]["rules"][code]
        final = b[name]["rules"][code]
        ensure(obj["source"] == name and obj["rule_id"] == code, "條件名稱不符")
        ensure(
            obj["oof_brier"] == ref["brier"]
            and obj["oof_logloss"] == ref["logloss"]
            and obj["bss_vs_track0"] == ref["bss"]
            and obj["raw_p"] == ref["p"]
            and obj["fdr_q"] == ref["bh"],
            "折外結果與紀錄不符",
        )
        ensure(
            obj["oot_bss"] == final["bss"]
            and obj["oot_holm"] == final["holm"]
            and obj["oot_perm"] == final["perm_p"],
            "時外結果與紀錄不同",
        )
    ensure(seen == set(expected), "逐項假設有缺漏")
    ensure(n == len(seen) + sum("-UNIT-" not in k for k in batches), "多重比較分母有異")
    return dict(batches=len(batches), conditions=len(seen), per_partition=n)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=STAGES)
    print(json.dumps(verify(parser.parse_args().stage), ensure_ascii=False))
