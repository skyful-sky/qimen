"""同族校正和完整比較表。逐欄零效應與不可移動的置換都保留。"""

import csv
import io

from ..data.common import ROOT, store
from ..ledger import append_event, read_events
from ..vault import ensure, sha256
from .custody import STAGES, manifest, read_json
from .evaluation import with_adjustment
from .execution import dump


def result_set(stage, split):
    if split not in ("oof", "oot"):
        raise ValueError("分區未登記")
    outcomes = {
        name: read_json(ROOT / f"reports/{stage}/{name}_{split}.json")
        for name in STAGES[stage][1]
    }
    n = with_adjustment(outcomes)
    return n, outcomes


def table_bytes(rows):
    fp = io.StringIO()
    writer = csv.DictWriter(
        fp, fieldnames=list(rows[0]), delimiter="\t", lineterminator="\n"
    )
    writer.writeheader()
    writer.writerows(rows)
    return fp.getvalue().encode()


def cells(r):
    row = {
        k: r[k]
        for k in (
            "n",
            "logloss",
            "brier",
            "bss",
            "delta_ll",
            "auroc",
            "accuracy",
            "ece",
            "clusters",
            "p",
            "holm",
            "bh",
            "perm_p",
            "tost_p",
            "tost_holm",
            "identical",
            "pass",
            "equiv_adjusted",
        )
    }
    for field in ("ci90", "ci95"):
        low, high = r[field] or (None, None)
        row[field + "_low"] = low
        row[field + "_high"] = high
    return row


def decision(r):
    if r["identical"]:
        return "預測相同，無增量"
    if r["pass"]:
        return "通過普通與置換門檻"
    if r["equiv_adjusted"]:
        return "落入預定等效帶"
    return "未通過，未證實等效"


def ordered(stage, data):
    models = []
    rules = []
    for name, r in data.items():
        source = read_json(ROOT / f"models/{stage}/{name}.json")
        ko = source["knockoff"]
        indices = {n: i for i, n in enumerate(source["features"])}
        for tag, v in sorted(r["models"].items(), key=lambda a: -a[1]["bss"]):
            models.append(
                dict(source=name, model=tag, **cells(v), decision=decision(v))
            )
        for j, (code, v) in enumerate(
            sorted(r["rules"].items(), key=lambda a: (-a[1]["bss"], a[0]))
        ):
            i = indices[code]
            rules.append(
                dict(
                    source=name,
                    rank=j + 1,
                    rule_id=code,
                    coverage_n=v["coverage_n"],
                    **cells(v),
                    discovery_beta=source["single"]["beta"][i],
                    ko_w=ko["w"][i],
                    ko_q=ko["q"][i],
                    ko_selected=ko["selected"][i],
                    train_low=ko["interval"][0][i],
                    train_high=ko["interval"][1][i],
                    train_equiv=ko["equivalent"][i],
                    decision=decision(v),
                )
            )
    return models, rules


def export(stage):
    folder = ROOT / f"reports/{stage}"
    primary = read_json(manifest(stage))
    both = {}
    for split in ("oof", "oot"):
        n, reports = result_set(stage, split)
        ensure(n == primary["family_size"], "校正分母有異")
        if split == "oot":
            ensure(
                all(
                    r["freeze_sha256"] == sha256(manifest(stage))
                    for r in reports.values()
                ),
                "時外版本不同",
            )
        both[split] = reports
        rows, conditions = ordered(stage, reports)
        names = "natal" if stage == "natal" else "dynamic"
        items = read_json(ROOT / f"configs/{names}_rules.json")["rules"]
        definitions = {r["rule_id"]: r for r in items}
        for r in conditions:
            info = definitions[r["rule_id"]]
            r.update(school=info["school"], condition=info["condition"])
        store(folder / f"models_{split}.tsv", table_bytes(rows))
        store(folder / f"rules_{split}.tsv", table_bytes(conditions))
    return both


def ledger_outcomes(stage, both):
    """每批的逐欄全表另作不可覆寫子紀錄。母紀錄的單值顯示預定 BSS 最高的項。"""
    path = ROOT / "experiments/forking_paths_ledger.jsonl"
    plan = read_json(ROOT / f"configs/{stage}_trials.json")
    prefix = "G2A" if stage == "natal" else "G2B"
    opened = {r["exp_id"]: r for r in read_events(path)}
    children = []
    closures = []
    for name, design in plan.items():
        oof, oot = both["oof"][name], both["oot"][name]
        for tag in design["trials"]:
            uid = f"{prefix}-M-{name}-{tag}"
            ref = opened[uid]
            ensure(ref["event"] == "register", "試驗重複結案")
            if tag.startswith("UNIT-"):
                codes = design["units"][tag[5:]]
                rows = []
                for code in codes:
                    a = oof["rules"][code]
                    b = oot["rules"][code]
                    rows.append(
                        dict(
                            exp_id=uid + "/" + code,
                            source=name,
                            rule_id=code,
                            track=ref["track"],
                            timestamp_utc=ref["timestamp_utc"],
                            git_sha=ref["git_sha"],
                            hypothesis=ref["hypothesis"],
                            split_used=ref["split_used"],
                            oof_logloss=a["logloss"],
                            oof_brier=a["brier"],
                            bss_vs_track0=a["bss"],
                            raw_p=a["p"],
                            fdr_q=a["bh"],
                            holm=a["holm"],
                            perm=a["perm_p"],
                            oot_bss=b["bss"],
                            oot_p=b["p"],
                            oot_holm=b["holm"],
                            oot_perm=b["perm_p"],
                            decision=decision(b),
                        )
                    )
                children.extend(rows)
                lead = max(codes, key=lambda k: oof["rules"][k]["bss"])
                a = oof["rules"][lead]
                message = f"{len(codes)} 項逐一入族。母列顯示折外 BSS 最高的 {lead}，不據此改模。詳 {stage}_rule_outcomes.jsonl。"
            else:
                a, b = oof["models"][tag], oot["models"][tag]
                note = "相對飛星" if tag.startswith("H2H") else "相對普通"
                if tag.startswith("INC-"):
                    note = "外應相對標準 R2。下列為相對 R2 的增量，母列 bss_vs_track0 另填含外應模型對普通之 BSS"
                    a = {**a, "bss": oof["models"][design["pairs"][tag][0]]["bss"]}
                message = f"{note}。開放時外 BSS {b['bss']:+.6f}，置換 p {b['perm_p']:.5g}。{decision(b)}。"
            closures.append((ref, message, a))
    sidecar = path.parent / f"{stage}_rule_outcomes.jsonl"
    with sidecar.open("xb") as f:
        f.writelines(dump(c) for c in children)
    for ref, note, a in closures:
        append_event(
            path,
            ref["exp_id"],
            ref["track"],
            ref["hypothesis"],
            ref["split_used"],
            "close",
            decision=note,
            oof_logloss=a["logloss"],
            oof_brier=a["brier"],
            bss_vs_track0=a["bss"],
            raw_p=a["p"],
            fdr_q=a["bh"],
        )
    return len(closures), len(children)
