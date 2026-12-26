"""從已公開的彙總、排名、Git 歷史重核雙段結論，不使用逐人資料。"""

from __future__ import annotations

import json

import numpy as np
import pandas as pd
from statsmodels.stats.multitest import multipletests

from qimen_lab.expansion.analysis import (
    PRODUCTION,
    SECTIONS,
    SUMMARY,
    analyze,
    outputs,
    summary,
)
from qimen_lab.expansion.partition import active, metadata
from qimen_lab.expansion.protocol import LEDGER, REPORT, entries, registered, total
from qimen_lab.ledger import FIELDS, read_events
from qimen_lab.research.custody import read_json
from qimen_lab.vault import ensure


def independent_checks(part, panels):
    tests = [
        (name, key, r)
        for name, s in panels.items()
        for group in ("models", "rules")
        for key, r in s[group].items()
    ]
    size = total()
    for source, field, method in [
        ("p", "holm", "holm"),
        ("p", "bh", "fdr_bh"),
        ("tost_p", "tost_holm", "holm"),
    ]:
        ps = [r[source] for _, _, r in tests] + [1.0] * (size - len(tests))
        expected = multipletests(ps, method=method)[1][: len(tests)]
        actual = [r[field] for _, _, r in tests]
        ensure(np.allclose(actual, expected, atol=1e-13, rtol=0), "獨立多重校正有異")
    for name, key, r in tests:
        s = panels[name]
        ref = (
            s["baseline"]
            if key not in registered()[name]["pairs"]
            else s["models"][registered()[name]["pairs"][key][1]]
        )
        ensure(
            np.isclose(1 - r["brier"] / ref["brier"], r["bss"], rtol=0, atol=1e-12)
            and np.isclose(
                ref["logloss"] - r["logloss"], r["delta_ll"], rtol=0, atol=1e-12
            ),
            "統計先驗或比較參照有異",
        )
        ps = [r["cohort_p"], r["shift_p"]]
        if key in s["models"]:
            ps.append(r["shift_brier_p"])
        ensure(
            r["perm_p"] == max(ps)
            and all(
                1 <= p * 1001 <= 1001 and abs(round(p * 1001) - p * 1001) < 1e-10
                for p in ps
            ),
            "置換加一法有異",
        )
        ensure(
            not r["identical"] or not (r["pass"] or r["equiv_adjusted"]),
            "相同預測不可判定優勢或等效",
        )
        ensure(s["n"] == r["n"] and s["movable"] <= s["n"], "樣本分母不同")
        if s["movable"] == 0:
            ensure(r["cohort_p"] == 1, "不可交換分區出現誤判")
    return {
        "partition": part,
        "measured": len(tests),
        "reserved": size - len(tests),
        "models": sum(len(r["models"]) for r in panels.values()),
        "rules": sum(len(r["rules"]) for r in panels.values()),
    }


def check_logged(results, stats):
    """檢查全部預登記批次。成對對照的 BSS 欄仍以普通基準為分母。"""
    records = {}
    for row in read_events(LEDGER):
        if row["track"] == "G45-Eval":
            records.setdefault(row["exp_id"], []).append(row)
    for uid, track, desc, split, _, _ in entries():
        reg, closed = records.pop(uid)
        ensure(
            reg["event"] == "register"
            and closed["event"] == "close"
            and reg["timestamp_utc"] <= closed["timestamp_utc"]
            and closed["decision"]
            and all(
                (r["track"], r["hypothesis"], r["split_used"]) == (track, desc, split)
                for r in (reg, closed)
            ),
            "多領域登記或結案有異",
        )
        name, tag = uid.removeprefix("G45-").split("-", 1)
        expected = dict.fromkeys(FIELDS[:-1])
        if name in stats["missing"]:
            ensure("未執行" in closed["decision"], "缺額不應評分")
        else:
            a = results["oof"][name]
            if tag == "T0-Stat":
                expected.update(
                    oof_brier=a["baseline"]["brier"],
                    oof_logloss=a["baseline"]["logloss"],
                    bss_vs_track0=0.0,
                )
            elif tag.startswith("UNIT-"):
                keys = registered()[name]["units"][tag[5:]]
                ensure(
                    all(set(keys) <= set(results[k][name]["rules"]) for k in SECTIONS),
                    "批次中有未納入統計表的規則",
                )
            elif tag != "T0-Placebo":
                v = a["models"][tag]
                target = registered()[name]["pairs"].get(tag, [tag])[0]
                expected.update(
                    oof_brier=v["brier"],
                    oof_logloss=v["logloss"],
                    bss_vs_track0=a["models"][target]["bss"],
                    raw_p=v["p"],
                    fdr_q=v["bh"],
                )
        ensure(
            all(closed[k] == v for k, v in expected.items()), "實驗鏈數值與統計表不同"
        )
    ensure(not records, "多餘結案")


def verify():
    results, receipt = analyze()
    stats = summary(results, receipt)
    ensure(read_json(SUMMARY) == stats, "彙總不同")
    ensure(
        read_json(PRODUCTION) == {n: d["deploy"] for n, d in stats["tasks"].items()},
        "生產路線異動",
    )
    files = outputs(results, stats)
    ensure(all(p.read_bytes() == v for p, v in files.items()), "衍生表重建差異")
    audit = [independent_checks(k, results[k]) for k in SECTIONS]
    for k in ("models", "rules", "consensus", "selection"):
        data = pd.read_parquet(REPORT / f"{k}.parquet")
        ensure(set(data.task) == set(active()), "衍生表任務不完整")
    for key, item in stats["tasks"].items():
        ensure(
            item["trials"] == len(registered()[key]["candidates"]) <= 5, "候選次數有異"
        )
        if item["deploy"] != "T0":
            ensure(
                all(
                    results[part][key]["models"][item["deploy"]]["pass"]
                    and results[part][key]["models"][item["deploy"]]["bss"] >= 0.002
                    for part in SECTIONS
                ),
                "部署未經雙段驗證",
            )
    ensure(
        set(stats["missing"])
        == {k for k, v in metadata()["datasets"].items() if v["excluded"]},
        "缺額有變",
    )
    check_logged(results, stats)
    return {"receipt": receipt, "independent": audit}


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
