"""從 Git、承諾和彙總重核終期。不讀取保管工作區，亦無模型或解析器入口。"""

from __future__ import annotations

import hashlib
import json
import math
import re
import subprocess
from datetime import datetime
from pathlib import Path

import numpy as np
import zstandard as zstd
from scipy.stats import binom
from statsmodels.stats.multitest import multipletests

ROOT = Path(__file__).resolve().parents[1]
APPROVED = "3a803c51270e9cd4c8def8ecb52b3238676c6c5adeeaa830c59c2ef0c1d4a227"
LOCK_COMMIT = "7815826c249c6eec38eebcdecca7289f6f1b35f4"
CLAIM_COMMIT = "64e3a118dad5d50ada9ea861e6d9892549ee0d0e"
LOCK = "configs/frozen_models_manifest.json"
VAULT = "data/vault_sealed/manifest_sha256.json"
CLAIM = "state/gate3_claim.json"
PRED = "state/gate3_predictions.json"
RECEIPT = "reports/gate3_vault_receipt.json"
SUPP = "reports/terminal/supplement.json.zst"
SPEC = "state/gate3_measurement.json"
AUTH = "state/gate3_authorization.json"
PREFIX = (
    "data/discovery/",
    "data/features/",
    "data/oof/",
    "data/telemetry/",
    "configs/",
    "models/",
    "experiments/",
    "scripts/",
    "tests/",
    "src/",
    "reports/",
    "audit/",
    "state/",
)
TOP = {
    "AGENTS.md",
    ".gitattributes",
    ".gitignore",
    "pyproject.toml",
    "package.json",
    "package-lock.json",
    VAULT,
}


def check(ok, why):
    if not ok:
        raise ValueError(why)


def blob(name):
    p = ROOT / name
    check(
        (name in TOP or name.startswith(PREFIX))
        and p.resolve() == p
        and p.is_file()
        and p.stat().st_nlink == 1
        and p.stat().st_size < 10_000_000,
        "超出公開檔案範圍",
    )
    return p.read_bytes()


def read(name):
    data = blob(name)
    if name.endswith(".zst"):
        data = zstd.ZstdDecompressor().decompress(data, max_output_size=24_000_000)
    return json.loads(data)


def digest(name):
    return hashlib.sha256(blob(name)).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def close(a, b):
    return math.isclose(a, b, abs_tol=1e-12, rel_tol=1e-12)


def timestamp(t):
    dt = datetime.fromisoformat(t)
    check(dt.utcoffset().total_seconds() == 0, "時間必須為 UTC")
    return dt


def anchor():
    proof, reg, fc = read(RECEIPT), read(CLAIM), read(PRED)
    fn = read(LOCK)
    check(
        proof["claim"] == reg
        and reg["git_sha"] == CLAIM_COMMIT
        and reg["frozen_sha256"] == APPROVED == digest(LOCK)
        and reg["manifest_sha256"] == digest(VAULT)
        and len(fn["files"]) == 645,
        "正式收據未連接原始凍結",
    )
    git("merge-base", "--is-ancestor", LOCK_COMMIT, CLAIM_COMMIT)
    git("merge-base", "--is-ancestor", CLAIM_COMMIT, "HEAD")
    check(git("show", LOCK_COMMIT + ":" + LOCK) == blob(LOCK), "非核准清單")
    for n, h in fn["files"].items():
        check(digest(n) == h, "原有固定檔有變動")
    prior = json.loads(git("show", CLAIM_COMMIT + ":state/PROJECT_STATE.json"))
    check(
        prior["stage"] == "Stage 5"
        and prior["unseal_count"] == 0
        and prior["unseal_hold"] is False
        and prior["gates"]["G3"]["measurement_sha256"] == digest(SPEC)
        and prior["gates"]["G3"]["authorization_sha256"] == digest(AUTH),
        "授權對位失敗",
    )
    spec = read(SPEC)
    check(
        timestamp(read(AUTH)["authorized_utc"])
        <= timestamp(spec["registered_utc"])
        <= timestamp(reg["utc"])
        <= timestamp(proof["completed"]),
        "時序顛倒",
    )
    for name, h in spec["files"].items():
        check(
            name.startswith(("audit/", "tests/"))
            and h == digest(name)
            and git("show", CLAIM_COMMIT + ":" + name) == blob(name),
            "補充量測程式有變動",
        )
    check(
        fc["claim_sha256"] == digest(CLAIM)
        and proof["summary"]["prediction_sha256"] == digest(PRED)
        and bool(re.fullmatch(r"[a-f0-9]{64}", fc["prediction_sha256"])),
        "凍結預測與申領有誤",
    )
    extra = read(SUPP)
    check(
        not extra["errors"]
        and extra["receipt_sha256"] == digest(RECEIPT)
        and extra["measurement_sha256"] == digest(SPEC),
        "描述性統計有誤",
    )
    return proof, fc, extra


def unpack():
    summary = read(RECEIPT)["summary"]
    datasets = {}
    listed = {SUPP}
    for kind in ["panel", "source", "life"]:
        for name, link in summary[kind].items():
            if link is None:
                check(kind == "life", "原資料缺少結果")
                continue
            path = f"reports/terminal/{kind}/{name}.json.zst"
            check(
                link["path"] == path and digest(path) == link["sha256"],
                "正式收據與摘要檔不同",
            )
            datasets[(kind, name)] = read(path)
            listed.add(path)
    check(
        {str(p.relative_to(ROOT)) for p in (ROOT / "reports/terminal").rglob("*.zst")}
        == listed,
        "終期壓縮檔不完整",
    )
    return datasets


def panels(data, fc, extra, plan):
    public = read("reports/contest_audit.json")
    check(
        set(extra["subsets"]) == set(plan["strata"])
        and fc["series"] == len(plan["models"])
        and fc["positions"] == len(plan["shifts"]),
        "競賽分區或序列有變",
    )
    for k in plan["strata"]:
        a = data["panel", k]
        b = a["baseline"]
        sub = extra["subsets"][k]
        c = a["coverage"]
        n = b["n"]
        check(
            n == (public["retained"] if k == "pooled" else public[k])
            and sum(c["reasons"].values()) == n
            and sum(a["choices"].values()) == n
            and close(a["random"], sum(q / int(j) for j, q in a["choices"].items()) / n)
            and n
            >= c["parsed"]
            >= c["mapped"]
            >= c["any_changed"]
            >= c["any_choice_changed"]
            >= 0
            and c["reasons"].get("完整投影", 0) == c["mapped"]
            and a["bootstrap"] == 5000
            and set(a["models"]) == set(plan["models"][1:])
            and not a["rules"],
            "競賽分母有誤",
        )
        check(
            all(c[g] == sub[g]["n"] for g in ("mapped", "any_changed"))
            and set(sub["specific"]) == set(plan["models"][3:]),
            "子集人數有誤",
        )
        for key, part in sub["specific"].items():
            check(part["n"] == a["models"][key]["changed"], "路線改變比例不符")
        for v in [sub["mapped"], sub["any_changed"], *sub["specific"].values()]:
            if v["n"] < 2:
                check(set(v) == {"n", "subjects"}, "單題不應披露得分")
            else:
                check(
                    all(
                        close(1 - z["brier"] / v["baseline"]["brier"], z["bss"])
                        for z in v["models"].values()
                    ),
                    "子集 BSS 有誤",
                )
        seq = [b] + [a["models"][label] for label in plan["models"][1:]]
        for idx, rec in enumerate(seq):
            check(
                rec["n"] == n and close(rec["accuracy"], rec["raw"] / n), "命中數有誤"
            )
            if idx >= 3 and not c["any_changed"]:
                check(
                    rec["identical"]
                    and rec["raw"] == b["raw"]
                    and rec["perm_p"] == 1
                    and rec["choice_changed"] == 0,
                    "未產生投影卻有增益",
                )
            if k == "pooled":
                check(
                    sum(year["raw"][idx] for year in a["by_year"].values())
                    == rec["raw"],
                    "逐屆總分有誤",
                )
        for year, ed in a["by_year"].items():
            orig = next(x for x in public["editions"] if x["year"] == int(year))
            check(
                ed["complete"] == (ed["n"] == orig["questions"])
                and len(ed["raw"]) == len(seq)
                and all(0 <= s <= ed["n"] for s in ed["raw"]),
                "屆次分母有誤",
            )
            if int(year) >= 2018 and ed["complete"]:
                check(
                    ed["n"] == 40
                    and len(ed["trimmed"]) == len(seq)
                    and all(
                        0 <= t <= 30 and 0 <= r - t <= 10
                        for r, t in zip(ed["raw"], ed["trimmed"], strict=True)
                    ),
                    "跳水分數不合法",
                )
            else:
                check(ed["trimmed"] is None, "殘缺屆或早期不適用跳水分")
    p = data["panel", "pooled"]
    c = p["coverage"]
    check(
        (
            fc["n"],
            fc["subjects"],
            fc["mapped"],
            fc["parsed"],
            fc["changes"],
            fc["top_changes"],
        )
        == (
            p["baseline"]["n"],
            c["subjects"],
            c["mapped"],
            c["parsed"],
            c["any_changed"],
            c["any_choice_changed"],
        ),
        "彙總與答案前預測承諾不符",
    )
    for key in ["raw", "n"]:
        check(
            p["baseline"][key]
            == sum(data["panel", g]["baseline"][key] for g in ("gold", "silver")),
            "金銀分母或分數有誤",
        )
    check(
        sum(z["n"] for z in p["school2018"].values()) == p["by_year"]["2018"]["n"],
        "師門分母不符",
    )


def check_source(kind, k, r, plan, proof, extra, life):
    reg = proof["claim"]
    if kind == "source":
        a = read(f"state/final_{k}.json")
        b = read(f"state/final_{k}_pred.json")
        manifest = read(f"data/discovery/manifests/{k}.json")["parts"]["confirmation"]
        n = manifest["rows"] * (2 if k == "quake" else 1)
        check(
            a == dict(**reg, source=k, data_sha256=manifest["sha256"])
            and b["source"] == k
            and b["n"] == n,
            "原來源申領有誤",
        )
        count = plan["sources"][k]
        check(
            set(r["models"]) == set(count["models"])
            and len(r["rules"]) == count["rules"],
            "檢定位置有誤",
        )
    else:
        a = read(f"state/domains_confirmation/{k}.json")
        b = read(f"state/domains_confirmation/{k}_pred.json")
        meta = life[k]["parts"]["confirmation"]
        n = meta["rows"]
        spec = read("configs/domain_trials.json")[k]
        check(
            not life[k]["excluded"]
            and a["source"] == r["source"] == k
            and a["rows"] == n == r["n"]
            and a["part"] == "confirmation"
            and a["git_sha"] == reg["git_sha"]
            and a["freeze_sha256"] == r["freeze_sha256"] == APPROVED
            and a["data_sha256"] == meta["sha256"]
            and (r["first"], r["last"]) == (meta["first"], meta["last"])
            and all(b[f] == v for f, v in a.items())
            and timestamp(reg["utc"])
            <= timestamp(a["utc"])
            <= timestamp(b["predicted_utc"])
            <= timestamp(proof["completed"])
            and r["model_sha256"] == digest(f"models/expansion/{k}.json.zst"),
            "生命事件申領有誤",
        )
        check(
            set(r["models"]) == set(spec["predictions"]) | set(spec["pairs"])
            and set(r["rules"])
            == {i for group in spec["units"].values() for i in group}
            and len(r["models"]) + len(r["rules"]) == plan["life_tests"][k],
            "任務或條件名冊不同",
        )
    check(
        b["prediction_sha256"] == r["prediction_sha256"]
        and r["baseline"]["n"] == n >= r["movable"] >= 0,
        "承諾或觀測數不同",
    )
    for e in extra["directions"][k].values():
        check(
            e["n"] == n
            and close(e["posthoc"] + e["reversed"], e["any"] + e["both"])
            and close(e["both"] + e["unique"], e["any"]),
            "可解釋性聯集核算不符",
        )


def pairs(kind, k):
    if kind == "life":
        return read("configs/domain_trials.json")[k]["pairs"]
    if kind == "panel":
        return {}
    if k in read("configs/natal_trials.json"):
        return {
            "H2H-Tianji": ["R2-Tianji", "R2-Feixing"],
            "H2H-classic": ["R1-Tianji", "R1-Feixing"],
        }
    return read("configs/dynamic_trials.json")[k]["pairs"]


def family(rows):
    for (kind, k), r in rows.items():
        comparisons = pairs(kind, k)
        for group in ("models", "rules"):
            for key, item in r[group].items():
                left, right = (
                    comparisons[key]
                    if group == "models" and key in comparisons
                    else (key, "T0-Stat" if kind == "panel" else "T0")
                )
                ref = (
                    r["baseline"] if right in ("T0", "T0-Stat") else r["models"][right]
                )
                yield kind, k, group, key, left, right, item, ref


def corrections(records, denominator):
    """以獨立函式庫重核每個測量值；未實測位置維持 p=1。"""
    all_rows = []
    mc = []
    for kind, name, group, key, left, right, z, base in records:
        check(
            z["n"] == base["n"]
            and close(z["bss"], 1 - z["brier"] / base["brier"])
            and close(z["delta_ll"], base["logloss"] - z["logloss"]),
            "效應量參照有異",
        )
        check(
            0 <= z["accuracy"] <= 1
            and 0 <= z["ece"] <= 1
            and z["brier"] > 0
            and z["logloss"] >= 0,
            "損失或校準超界",
        )
        check(
            z["pass"]
            == (
                not z["identical"]
                and z["bss"] > 0
                and z["delta_ll"] > 0
                and z["holm"] < 0.01
                and z["bh"] <= 0.05
                and z["perm_p"] < 0.01
            )
            and z["equiv_adjusted"] == (not z["identical"] and z["tost_holm"] < 0.05),
            "優勢或等效條件異動",
        )
        if z["identical"]:
            check(z["p"] == z["tost_p"] == 1, "相同機率未單列")
        if kind == "panel":
            ps = [1.0] if key.startswith("T0-") else [z["perm_bss"], z["perm_ll"]]
        elif kind == "life":
            ps = [z["shift_p"], z["cohort_p"]]
            if group == "models":
                ps.append(z["shift_brier_p"])
        else:
            ps = [z["perm_p"]]
        check(
            max(ps) == z["perm_p"]
            and all(0 < p <= 1 and close(round(p * 1001), p * 1001) for p in ps),
            "千次置換尾率不符合加一法",
        )
        all_rows.append(z)
        if group == "models":
            t = z["mcnemar"]
            wins, losses = t["wins"], t["losses"]
            expected = binom.sf(wins - 1, wins + losses, 0.5)
            check(
                wins + losses <= t["comparable"] <= z["n"]
                and close(t["p"], expected)
                and z["bootstrap"]["draws"] == 5000
                and z["bootstrap"]["clusters"] == z["clusters"],
                "配對命中或群集自助統計有異",
            )
            mc.append(t)
    for seq, src, dest, mode in [
        (all_rows, "p", "holm", "holm"),
        (all_rows, "p", "bh", "fdr_bh"),
        (all_rows, "tost_p", "tost_holm", "holm"),
        (mc, "p", "holm", "holm"),
    ]:
        raw = [v[src] for v in seq] + [1.0] * (denominator - len(seq))
        check(
            len(raw) == denominator
            and np.isfinite(raw).all()
            and min(raw) >= 0
            and max(raw) <= 1,
            "校正分母或 p 值有誤",
        )
        corrected = multipletests(raw, method=mode)[1][: len(seq)]
        check(
            np.allclose(corrected, [v[dest] for v in seq], rtol=0, atol=1e-12),
            "多重校正無法重建",
        )
    return len(mc), len(all_rows) - len(mc)


def tally(rows):
    rows = list(rows)
    identical = sum(z["identical"] for z in rows)
    equivalent = sum(z["equiv_adjusted"] for z in rows)
    passed = sum(z["pass"] for z in rows)
    crossing = sum(z["pass"] and z["equiv_adjusted"] for z in rows)
    return {
        "n": len(rows),
        "passed": passed,
        "equivalent": equivalent,
        "identical": identical,
        "both": crossing,
        "inconclusive": len(rows) - identical - equivalent - passed + crossing,
    }


def verify():
    proof, fc, extra = anchor()
    data = unpack()
    plan = read("configs/terminal_plan.json")
    life = read("data/discovery/domains/manifest.json")["datasets"]
    names = {
        k
        for k, v in life.items()
        if not v["excluded"] and v["parts"]["confirmation"]["rows"]
    }
    expected = (
        {("panel", k) for k in plan["strata"]}
        | {("source", k) for k in plan["sources"]}
        | {("life", k) for k in names}
    )
    check(
        set(data) == expected
        and len(names) == 30
        and len(plan["sources"]) == 9
        and set(extra["directions"]) == names | set(plan["sources"])
        and set(life) == set(proof["summary"]["life"]) == set(plan["life_tests"]),
        "任務名冊有異",
    )
    panels(data, fc, extra, plan)
    for (kind, k), v in data.items():
        check(v["permutations"] == 1000, "置換次數不同")
        if kind != "panel":
            check_source(kind, k, v, plan, proof, extra, life)
    records = list(family(data))
    denom = plan["terminal_tests"] + plan["mcq_tests"]
    short = sum(plan["life_tests"][k] for k in set(life) - names)
    check(
        denom == 24872
        and proof["summary"]["family"]
        == {"denominator": denom, "observed": len(records), "missing": short}
        and short + len(records) == denom,
        "預定位置及實測分母有誤",
    )
    models, rules = corrections(records, denom)
    counts = {
        kind: {
            group: tally(
                row[6] for row in records if row[0] == kind and row[2] == group
            )
            for group in ["models", "rules"]
        }
        for kind in ["panel", "source", "life"]
    }
    n = {
        kind: sum(v["baseline"]["n"] for (group, k), v in data.items() if group == kind)
        for kind in ("source", "life")
    }
    return {
        "receipt_sha256": digest(RECEIPT),
        "prediction_sha256": digest(PRED),
        "supplement_sha256": digest(SUPP),
        "frozen_sha256": APPROVED,
        "claim_commit": CLAIM_COMMIT,
        "family": proof["summary"]["family"],
        "models": models,
        "rules": rules,
        "n": n,
        "external_tasks": len(names) + len(plan["sources"]),
        "counts": counts,
        "coverage": data["panel", "pooled"]["coverage"],
    }


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
