"""對全部來源的固定對比和提取規則一起調整。結果不作二次選校。"""

from ..data.common import ROOT, store
from ..data.splits import NAMES, NATAL
from ..ledger import append_many, read_events
from ..research.custody import read_json
from ..research.evaluation import with_adjustment
from ..research.execution import save
from ..research.summary import cells, decision, table_bytes
from ..vault import ensure, sha256
from .protocol import LEDGER, MODELS, PLAN, PREREG, PROPOSALS, REPORTS

TEST = PLAN["tests"]
DEPLOY = ROOT / "configs/production_routes.json"


def adjusted():
    a = {k: read_json(REPORTS / f"{k}.json") for k in NAMES}
    total = with_adjustment(a)
    plan = read_json(PREREG)
    specs = read_json(PROPOSALS)
    threshold = TEST["min_gain"]
    for name, r in a.items():
        ensure(set(r["models"]) == set(plan[name]["models"]), "總體對比不符")
        ensure(
            set(r["rules"])
            == {v["rule_id"] for v in specs.get(name, {}).get("rules", [])},
            "逐項對比不符",
        )
        for kind in ["models", "rules"]:
            for v in r[kind].values():
                v["eligible"] = bool(
                    v["pass"]
                    and v["bss"] >= threshold
                    and v["bh"] <= TEST["fdr"]
                    and (kind == "models" or v["stable"])
                )
    ensure(
        total
        == read_json(ROOT / "state/PROJECT_STATE.json")["gates"]["G2-C"]["family_size"],
        "融合分母錯誤",
    )
    return a


def deployment(a):
    out = {}
    for name, r in a.items():
        stage = "natal" if name in NATAL else "dynamic"
        prior = read_json(ROOT / f"configs/{stage}_oot_freeze.json")["datasets"][name][
            "deploy_before_fusion"
        ]
        eligible = [
            k
            for k in ["R4-Stack", "R4-Augmented", "R4-Gated"]
            if k in r["models"] and r["models"][k]["eligible"]
        ]
        use = max(eligible, key=lambda k: r["models"][k]["bss"]) if eligible else prior
        out[name] = dict(
            route=use,
            eligible=eligible,
            proposed=[k for k, v in r["rules"].items() if v["eligible"]],
            prior=prior,
            sha256=sha256(MODELS / f"{name}.json"),
        )
    return out


def exports(a):
    overall, unit, curves, direction, association = [], [], [], [], []
    specs = read_json(PROPOSALS)
    for name, r in a.items():
        props = {u["rule_id"]: u for u in specs.get(name, {}).get("rules", [])}
        for k, v in r["models"].items():
            overall.append(
                dict(source=name, model=k, **cells(v), eligible=v["eligible"])
            )
        for k, v in r["rules"].items():
            u = props[k]
            unit.append(
                dict(
                    source=name,
                    rule_id=k,
                    condition=u["condition"],
                    **cells(v),
                    decades=v["decades"],
                    positive=v["positive_decades"],
                    wins=v["wins"],
                    stable=v["stable"],
                    eligible=v["eligible"],
                )
            )
        for z in r["selective"]["grid"]:
            curves.append(dict(source=name, **z))
        for key, item in r["directional"].items():
            direction.append(dict(source=name, school=key, **item))
        m = r["association"]
        for j, t in enumerate(m["names"]):
            for i, s in enumerate(m["names"][:j]):
                association.append(
                    dict(
                        source=name,
                        model_a=s,
                        model_b=t,
                        cov=m["covariance"][i][j],
                        residual=m["errors"][i][j],
                        increment=m["increments"][i][j],
                        n=m["n"],
                    )
                )
    for key, v in [
        ("models", overall),
        ("rules", unit),
        ("coverage", curves),
        ("specificity", direction),
        ("correlation", association),
    ]:
        store(REPORTS / (key + ".tsv"), table_bytes(v))
    expected = deployment(a)
    if DEPLOY.exists():
        ensure(read_json(DEPLOY) == expected, "已選策略不可變更")
    else:
        save(DEPLOY, expected)


def close(a):
    present = {r["exp_id"]: r for r in read_events(LEDGER)}
    batch = []
    for name, r in a.items():
        for k, v in {**r["models"], **r["rules"], "AUDIT": None}.items():
            uid = f"G2C-{name}-{k}"
            event = present[uid]
            ensure(event["event"] == "register", "重複結案")
            if v is None:
                entry = dict(
                    decision="已按同一來源計算殘差及增量相關、方向覆蓋和 20% 至 100% 曲線。無跨來源配對。"
                )
            else:
                accepted = "具後續複驗資格" if v["eligible"] else "未入選"
                note = f"{accepted}。{decision(v)}。Holm {v['holm']:.6g}，置換 {v['perm_p']:.6g}。"
                if k in r["rules"]:
                    note += f"同向年代 {v['positive_decades']}/{v['decades']}，外窗 {v['wins']}/4。"
                entry = dict(
                    oof_logloss=v["logloss"],
                    oof_brier=v["brier"],
                    bss_vs_track0=v["bss"],
                    raw_p=v["p"],
                    fdr_q=v["bh"],
                    decision=note,
                )
            batch.append(
                (
                    uid,
                    event["track"],
                    event["hypothesis"],
                    event["split_used"],
                    "close",
                    entry,
                )
            )
    append_many(LEDGER, batch)
    print("已結案", len(batch))
