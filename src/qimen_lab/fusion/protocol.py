"""融合任務白名單與訓練邊界。"""

import json
from functools import lru_cache

import numpy as np
import pandas as pd

from ..data.splits import NAMES, NATAL, ROOT
from ..ledger import read_events
from ..research.availability import known_at_close
from ..vault import check_seal, ensure, sha256

PLAN = json.loads((ROOT / "configs/fusion_plan.json").read_bytes())
LEDGER = ROOT / "experiments/forking_paths_ledger.jsonl"
PROPOSALS = ROOT / "configs/interaction_rules.json"
MODELS = ROOT / "models/fusion"
REPORTS = ROOT / "reports/fusion"
PREREG = ROOT / "configs/fusion_trials.json"
FROZEN = ROOT / "configs/frozen_models_manifest.json"
LABELS = {
    "R4-EBM": "可解釋提升交互",
    "R4-RuleFit": "稀疏樹路徑",
    "R4-Stack": "非負校準融合",
    "R4-Augmented": "加入兩組殘差規則的融合",
    "R4-Gated": "通過既定共識門檻才用增廣融合",
}


def require_phase():
    s = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    ensure(
        s["stage"] == "Stage 4"
        and s["vault_sealed"]
        and s["unseal_count"] == 0
        and not FROZEN.exists(),
        "目前不能調整融合",
    )
    check_seal(ROOT)
    for section, label in [("natal", "G2-A"), ("dynamic", "G2-B")]:
        lock = ROOT / f"configs/{section}_oot_freeze.json"
        ensure(sha256(lock) == s["gates"][label]["freeze_sha256"], "先行模型版本不同")
        m = json.loads(lock.read_bytes())
        ensure(
            all(
                sha256(ROOT / v["model"]) == m["files"][v["model"]]
                for v in m["datasets"].values()
            ),
            "先行權重異動",
        )


def check_registered(ids):
    records = {r["exp_id"]: r["event"] for r in read_events(LEDGER)}
    ensure(all(records.get(k) == "register" for k in ids), "比較未登記或已結案")


def families(name):
    if name not in NAMES:
        raise ValueError("不在登記資料內")
    inp = PLAN["inputs"]
    return list(inp["natal" if name in NATAL else "dynamic"]) + inp["natal_extra"].get(
        name, []
    )


def levels(name):
    return ["R2-" + v for v in families(name)] + list(PLAN["inputs"]["other"])


def development(name, d):
    a = np.flatnonzero(d.fold.to_numpy() < 0)
    return a[known_at_close(d.iloc[a])]


@lru_cache(2)
def book(natal):
    if natal:
        from ..natal.matrix import table
    else:
        from ..dynamic.catalog import table
    return table()


def design(name, d):
    """只讀已推送的發現盤面及本地 CURA 去重矩陣，沒有個人文字。"""
    if name not in NAMES:
        raise ValueError("來源無效")
    if name in NATAL:
        if name == "cura":
            from ..data.splits import encode, sha
            from ..natal.matrix import discovery_grid

            g = discovery_grid(name, d)
            mean = g.mean()
            schema = [r.rule_id for r in book(True).rules]
            check = encode(
                pd.DataFrame(np.rint(mean * 24).astype(np.int8), columns=schema)
            )
            expected = json.loads(
                (ROOT / "reports/natal/cura_tables.json").read_bytes()
            )
            ensure(
                sha(check) == expected["cura_atlas.parquet"]["sha256"], "限制矩陣有異"
            )
            return mean[g.rows].astype(np.float32)
        keys = pd.read_parquet(ROOT / f"data/features/{name}_index.parquet").key
        table = pd.read_parquet(ROOT / f"data/features/{name}_atlas.parquet")
        x = table.to_numpy(np.float32)[keys] / np.float32(24)
    else:
        table = pd.read_parquet(ROOT / f"data/features/dynamic/{name}.parquet")
        x = table.to_numpy(np.float32)
    ensure(
        len(x) == len(d)
        and list(table) == [r.rule_id for r in book(name in NATAL).rules],
        "判準未對位",
    )
    return x


def dates(name, d):
    if name in NATAL:
        return d.block.to_numpy() // 10 * 10
    return pd.to_datetime(d.ts, unit="s", utc=True).dt.year.to_numpy() // 10 * 10
