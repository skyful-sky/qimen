"""不接觸個別觀測的整體校正、既定生產規則及逐欄明細。"""

from __future__ import annotations

import io

import numpy as np
import pandas as pd

from ..data.common import ROOT
from ..ledger import append_many, read_events
from ..natal.domain_rules import book
from ..research.execution import dump
from ..research.statistics import adjust
from ..vault import ensure
from .execution import output, read, write_once
from .partition import active, guard, metadata
from .protocol import LEDGER, PLAN, REPORT, entries, registered, total
from .receipts import verify

SECTIONS = ("oof", "oot")
PRODUCTION = ROOT / "configs/domain_production.json"
TH = PLAN["conditions"]
SUMMARY = REPORT / "results.json"
COLUMNS = (
    "n",
    "rate",
    "mean_p",
    "logloss",
    "brier",
    "bss",
    "delta_ll",
    "auroc",
    "accuracy",
    "ece",
    "p",
    "holm",
    "bh",
    "tost_p",
    "tost_holm",
    "cohort_p",
    "shift_p",
    "shift_brier_p",
    "perm_p",
    "clusters",
    "coverage_n",
    "identical",
    "pass",
    "equiv_adjusted",
)


def corrected(p, size, method="holm"):
    """缺額或不支援的檢定一律以 1 填入註冊上限，絕不縮小分母。"""
    ensure(0 < len(p) <= size, "檢定數超過預登記")
    vals = np.ones(size)
    vals[: len(p)] = p
    return adjust(vals, method)[: len(p)]


def adjust_family(sources, size):
    items = [
        r for s in sources.values() for k in ("models", "rules") for r in s[k].values()
    ]
    p = [r["p"] for r in items]
    h = corrected(p, size)
    q = corrected(p, size, "bh")
    t = corrected([r["tost_p"] for r in items], size)
    for r, holm, bh, tost in zip(items, h, q, t, strict=True):
        r.update(holm=float(holm), bh=float(bh), tost_holm=float(tost))
        r["pass"] = bool(
            not r["identical"]
            and r["bss"] > 0
            and r["delta_ll"] > 0
            and holm < TH["alpha"]
            and bh <= TH["q"]
            and r["perm_p"] < TH["alpha"]
        )
        r["equiv_adjusted"] = bool(not r["identical"] and tost < 0.05)
    models = [r for s in sources.values() for r in s["models"].values()]
    m = corrected([r["mcnemar"]["p"] for r in models], size)
    for r, val in zip(models, m, strict=True):
        r["mcnemar"]["holm"] = float(val)
    return len(items)


def analyze():
    receipt = verify()
    results = {}
    for section in SECTIONS:
        results[section] = {k: read(output(k, section)) for k in active()}
        ensure(
            adjust_family(results[section], total()) == receipt["estimable"],
            "檢定分母異動",
        )
    return results, receipt


def production(oof, oot):
    """預案順序打破同分。時外只驗證，不能用來重排候選者或改動權重。"""

    def eligible(r):
        return r["pass"] and r["bss"] >= TH["gain"]

    proposed = [k for k in PLAN["production"] if eligible(oof[k])]
    if not proposed:
        return "T0"
    first = min(proposed, key=lambda key: oof[key]["brier"])
    return first if eligible(oot[first]) else "T0"


def streak(name, models):
    visits, misses = 0, 0
    for tag in registered()[name]["candidates"]:
        r = models["R2-" + tag]
        ensure(misses < TH["early_stop"], "超過五次止損")
        misses = 0 if r["pass"] and r["bss"] >= TH["gain"] else misses + 1
        visits += 1
    return dict(
        trials=visits, consecutive_misses=misses, stopped=misses >= TH["early_stop"]
    )


def summary(results, receipt):
    meta = metadata()
    out = dict(
        task_count=receipt["tasks"],
        **{k: v for k, v in receipt.items() if k != "tasks"},
        denominator=total(),
        permutations=TH["permutations"],
        missing={
            k: v["excluded"] for k, v in meta["datasets"].items() if v["excluded"]
        },
        splits={},
        tasks={},
    )
    for section, sources in results.items():
        desc = dict(
            movable=sum(s["movable"] for s in sources.values()),
            immobile=sum(not s["movable"] for s in sources.values()),
            single_class=sum(s["baseline"]["auroc"] is None for s in sources.values()),
            calibrated=sum(s["baseline"]["ece"] < 0.05 for s in sources.values()),
        )
        for kind in ("models", "rules"):
            rows = [r for src in sources.values() for r in src[kind].values()]
            desc[kind] = dict(
                n=len(rows),
                passed=sum(r["pass"] for r in rows),
                equivalent=sum(r["equiv_adjusted"] for r in rows),
                identical=sum(r["identical"] for r in rows),
                nominal=sum(r["bss"] > 0 and r["delta_ll"] > 0 for r in rows),
            )
        out["splits"][section] = desc
    for name in active():
        model = read(output(name, "model"))
        a, b = [results[sec][name] for sec in SECTIONS]
        ko = model["knockoff"]
        picked = sum(ko["selected"])
        ensure(
            not any(
                keep and (q > TH["q"] or dead)
                for keep, q, dead in zip(
                    ko["selected"], ko["q"], ko["equivalent"], strict=True
                )
            ),
            "替身篩選超標",
        )
        accepted = [
            rule.rule_id
            for rule, ok in zip(book().rules, ko["selected"], strict=True)
            if ok
            and a["rules"][rule.rule_id]["pass"]
            and b["rules"][rule.rule_id]["pass"]
        ]
        out["tasks"][name] = dict(
            n_train=model["n"],
            choice=model["choice"],
            choices=[f["choice"] for f in a["folds"]],
            selected=picked,
            accepted=accepted,
            fold_selected=[f["knockoff_selected"] for f in a["folds"]],
            solver_gap=max(
                [f["solver_max_gap"] for f in a["folds"]]
                + [v["gap"] for v in model["sparse"].values()]
                + [ko["gap"]]
            ),
            **streak(name, a["models"]),
            deploy=production(a["models"], b["models"]),
            **{
                sec: dict(
                    n=r["n"],
                    movable=r["movable"],
                    rate=r["baseline"]["rate"],
                    ece=r["baseline"]["ece"],
                    strong=r["consensus"]["strong"]["coverage"],
                )
                for sec, r in zip(SECTIONS, (a, b), strict=True)
            },
        )
    return out


def flatten(name, sec, kind, key, r):
    row = dict(task=name, split=sec, kind=kind, method=key)
    row.update({k: r.get(k) for k in COLUMNS})
    for q in ("ci95", "ci90"):
        row[q + "_low"], row[q + "_high"] = r.get(q) or (None, None)
    return row


def outputs(results, stats):
    tables = {"models": [], "rules": [], "consensus": [], "selection": []}
    for name in active():
        m = read(output(name, "model"))
        a = results["oof"][name]
        for fold, item in enumerate(a["folds"] + [m]):
            for tag, scores in item["inner"].items():
                n, ll, bs = np.sum(scores, axis=0)
                tables["selection"].append(
                    dict(
                        task=name,
                        outer=fold if fold < 4 else -1,
                        candidate=tag,
                        chosen=tag == item["choice"],
                        inner_n=int(n),
                        logloss=ll / n,
                        brier=bs / n,
                    )
                )
        for sec in SECTIONS:
            data = results[sec][name]
            tables["models"].append(
                flatten(name, sec, "baseline", "T0", data["baseline"])
            )
            for k, v in data["models"].items():
                pair = registered()[name]["pairs"].get(k)
                row = flatten(name, sec, "pair" if pair else "prediction", k, v)
                row.update(
                    target=pair[0] if pair else k,
                    reference=pair[1] if pair else "T0",
                    mcnemar=v["mcnemar"]["p"],
                    mcnemar_holm=v["mcnemar"]["holm"],
                    bootstrap_low=(v["bootstrap"]["bss"] or (None, None))[0],
                    bootstrap_high=(v["bootstrap"]["bss"] or (None, None))[1],
                )
                tables["models"].append(row)
            ko = m["knockoff"]
            ordered = sorted(
                data["rules"], key=lambda key: (-data["rules"][key]["bss"], key)
            )
            ranks = {k: j + 1 for j, k in enumerate(ordered)}
            for i, rule in enumerate(book().rules):
                k = rule.rule_id
                if k not in data["rules"]:
                    continue
                row = flatten(name, sec, "rule", k, data["rules"][k])
                row.update(
                    family=rule.family,
                    school=rule.school,
                    rank=ranks[k],
                    frozen_beta=m["single"]["beta"][i],
                    frozen_ko_q=ko["q"][i],
                    frozen_ko_keep=ko["selected"][i],
                    frozen_equiv=ko["equivalent"][i],
                    replicated=k in stats["tasks"][name]["accepted"],
                )
                tables["rules"].append(row)
            c = data["consensus"]
            for k, v in list(enumerate(c["grid"])) + [
                ("strong", c["strong"]),
                ("abstain", c["abstain"]),
            ]:
                tables["consensus"].append(
                    dict(task=name, split=sec, subset=str(k), **v)
                )
    res = {
        SUMMARY: dump(stats),
        PRODUCTION: dump({k: v["deploy"] for k, v in stats["tasks"].items()}),
    }
    for kind, rows in tables.items():
        df = pd.DataFrame(rows)
        stream = io.BytesIO()
        df.to_parquet(stream, index=False, compression="zstd", compression_level=13)
        res[REPORT / f"{kind}.parquet"] = stream.getvalue()
    return res


def publish():
    guard()
    results, receipt = analyze()
    stats = summary(results, receipt)
    for path, data in outputs(results, stats).items():
        if path.exists():
            ensure(path.read_bytes() == data, "既有分析摘要與重建不符")
        else:
            write_once(path, data)
    return stats


def close():
    """逐個登記結案，批次內每條的原始與校正機率另見規則表。"""
    guard()
    results, receipt = analyze()
    stats = summary(results, receipt)
    for path, data in outputs(results, stats).items():
        ensure(path.read_bytes() == data, "統計結果有變")
    opened = {r["exp_id"]: r for r in read_events(LEDGER)}
    batch = []

    def finish(uid, decision, **values):
        e = opened.pop(uid)
        ensure(e["event"] == "register", "已結案")
        batch.append(
            (
                uid,
                e["track"],
                e["hypothesis"],
                e["split_used"],
                "close",
                dict(decision=decision, **values),
            )
        )

    finish("G45-WD", f"分派 {metadata()['assignments']} 人，30 項可估，3 項缺額")
    finish("G45-RULE", "600 欄，138240 日格盤及 1920 組標量核算通過")
    from ..research.custody import read_json
    from .coverage import CHECK, SCHEMA
    from .transfer import LIFE

    primary = read_json(SCHEMA)["primary"]
    proof = read_json(CHECK)
    templates = read_json(REPORT / "transfer_templates.json")["total"]
    shapes = read_json(REPORT / "terminal_checks.json")
    ensure(proof["methods"] == LIFE and shapes["total"] == 24572, "介面證據不完整")
    finish(
        "G45-MAP",
        f"開放區 {primary['mapped']}/{primary['n']}，非競賽模板 {templates['matched']}/{templates['n']}，無實際競賽資料",
    )
    for label in LIFE:
        finish(
            "G2C-Bridge-" + label, "轉移機率、互斥條件及位移形狀通過，競賽成績待授權"
        )
    for name, v in registered().items():
        entry = shapes["checks"][name]
        ensure(
            entry["count"]
            == sum(len(a) for a in v["units"].values())
            + len(v["pairs"])
            + len(v["predictions"]),
            "終期接口檢定數不同",
        )
        if name in stats["missing"]:
            ensure(not entry["n"] and entry["stamp"] is None, "缺額不可預測")
            decision = "樣本不足，終期保留檢定名額"
        else:
            ensure(len(entry["stamp"]) == 64, "重建憑證有缺")
            decision = "發現區盲推論形狀通過，終期留待授權"
        finish("G2C-Final-" + name, decision)
    for uid, *_ in entries():
        name, tag = uid.removeprefix("G45-").split("-", 1)
        if name in stats["missing"]:
            finish(uid, "未執行，保留校正分母。" + "、".join(stats["missing"][name]))
            continue
        a, b = [results[sec][name] for sec in SECTIONS]
        if tag == "T0-Placebo":
            finish(
                uid,
                f"兩組各 1000 次。折外可移 {a['movable']}/{a['n']}，時外 {b['movable']}/{b['n']}",
            )
            continue
        if tag.startswith("UNIT-"):
            keys = registered()[name]["units"][tag[5:]]
            hit = sum(a["rules"][k]["pass"] and b["rules"][k]["pass"] for k in keys)
            finish(
                uid,
                f"{len(keys)} 項逐條校正，兩段通過 {hit}，逐項見 reports/expansion/rules.parquet",
            )
            continue
        if tag == "T0-Stat":
            v = a["baseline"]
            finish(
                uid,
                "一般先驗",
                oof_logloss=v["logloss"],
                oof_brier=v["brier"],
                bss_vs_track0=0.0,
            )
            continue
        v, w = a["models"][tag], b["models"][tag]
        ref = registered()[name]["pairs"].get(tag)
        bss = a["models"][ref[0]]["bss"] if ref else v["bss"]
        msg = "雙段通過" if v["pass"] and w["pass"] else "未通過雙段門檻"
        if ref:
            msg += f"，檢定參照 {ref[1]}，對 T0 欄為 {ref[0]}"
        if tag == "R2-nested":
            msg += f"，內選 {stats['tasks'][name]['choice']}"
        finish(
            uid,
            msg,
            oof_logloss=v["logloss"],
            oof_brier=v["brier"],
            bss_vs_track0=bss,
            raw_p=v["p"],
            fdr_q=v["bh"],
        )
    ensure(not any(r["event"] == "register" for r in opened.values()), "尚有未處理項目")
    append_many(LEDGER, batch)
    return len(batch)
