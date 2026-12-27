"""用標準函式庫實作凍結的共識分支，核實配置後才接受公開事件。"""

from __future__ import annotations

import hashlib
import json
import math
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PLAN_DIGEST = "a5a24504a0f53bb01184abbea0418b0aadb911c307422cdcbcdbfeae95eebe57"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def canonical(obj):
    return json.dumps(
        obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pinned(rel, digest):
    p = ROOT / rel
    require(
        p.is_relative_to(ROOT)
        and p.resolve() == p
        and p.is_file()
        and p.stat().st_size < 10_000_000,
        "檔案位置不符合規約",
    )
    data = p.read_bytes()
    require(sha(data) == digest, "檔案摘要異常 " + rel)
    return data


PLAN = json.loads(pinned("configs/prospective.json", PLAN_DIGEST))


def preflight():
    """只核公開版本。禁止載入原始資料或任何解封入口。"""
    state = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    require(
        state["stage"] in ("Stage 6", "ALL_STAGES_COMPLETE")
        and state["unseal_count"] == 1
        and state["unseal_hold"] is False
        and state["vault_files_locked"] is True
        and state["gates"]["G3"]["status"] == "passed"
        and state["gates"]["G3"]["receipt_sha256"] == PLAN["receipt_sha256"]
        and state["frozen_sha256"] == PLAN["frozen_sha256"],
        "G3 或保管狀態異常",
    )
    pinned("reports/gate3_vault_receipt.json", PLAN["receipt_sha256"])
    files = json.loads(
        pinned("configs/frozen_models_manifest.json", PLAN["frozen_sha256"])
    )["files"]
    require(len(files) == 645, "凍結版本數量異常")
    for path, digest in files.items():
        require(
            not path.startswith("data/vault_sealed/")
            or path == "data/vault_sealed/manifest_sha256.json",
            "禁止讀取競賽資料",
        )
        pinned(path, digest)

    def config(name):
        return json.loads(pinned(name, files[name]))

    routes = config("configs/production_routes.json")
    extra = config("configs/domain_production.json")
    require(
        len(routes) == 9
        and len(extra) == 30
        and set(extra.values()) == {"T0"}
        and all(m["route"] == "T0" for m in routes.values()),
        "生產路線非原定共識",
    )
    for name, column in [("market", "quote"), ("football", "closing")]:
        require(
            files[f"models/fusion/{name}.json"] == routes[name]["sha256"]
            and config(f"models/dynamic/{name}.json")["baseline"]
            == {"kind": "consensus", "column": column},
            "生產方法版本不符",
        )
    return state["gates"]["G4"]


def stamp(t):
    require(t.utcoffset() is not None, "時間缺少時區")
    return t.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def instant(s):
    if not isinstance(s, str) or len(s) > 50:
        raise ValueError("時間格式錯誤")
    t = datetime.fromisoformat(s)
    require(t.utcoffset() is not None, "時間缺少時區")
    return t.astimezone(UTC)


def window(t):
    return tuple(t + timedelta(hours=h) for h in PLAN["horizon_hours"])


def number(x):
    require(
        not isinstance(x, bool)
        and isinstance(x, (float, int, str))
        and len(str(x)) <= 48,
        "缺數值",
    )
    y = float(x)
    require(math.isfinite(y), "非有限值")
    return y


def uid(x):
    require(re.fullmatch("[1-9][0-9]{0,19}", str(x)), "編號不明")
    return str(x)


def consensus(feed, quote):
    """歷史收盤欄位在前瞻以明示時距的三項價格代理，凍結裁切不變。"""
    if feed in ("football", "epl"):
        require(isinstance(quote, list) and len(quote) == 3, "缺三項價格")
        q = list(map(number, quote))
        if feed == "football":
            require(
                min(q) > 1 and 0.9 <= sum(1 / v for v in q) <= 1.3, "十進制賠率異常"
            )
            q = [1 / v for v in q]
        else:
            lo, hi = PLAN["epl"]["sum"]
            require(min(q) > 0 and max(q) < 1 and lo <= sum(q) <= hi, "三向報價不完整")
        p = q[0] / sum(q)
    else:
        require(feed in ("metaculus", "polymarket"), "無生產路線")
        p = number(quote)
        require(0 < p < 1, "未決報價不能是終值")
    return min(0.999, max(0.001, p))


def predict(feed, key, deadline, info):
    p = consensus(feed, info["quote"])
    return {
        "kind": "forecast",
        "key": f"{feed}:{key}",
        "due": stamp(deadline),
        "evidence": info,
        "route": "T0",
        "p": p,
        "p0": p,
        "abstain": True,
    }


def losses(p, y):
    require(
        type(y) is int and y in (0, 1) and 0 < p < 1, "只允許明確二元結果與有界機率"
    )
    return ((p - y) ** 2, -math.log(p) if y else -math.log1p(-p))
