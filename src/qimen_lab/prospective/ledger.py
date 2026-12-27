"""每批一個新檔。每行連結上一行，首行連到正式收據。重讀時重算機率及逐筆得分。"""

from __future__ import annotations

import copy
import json
import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .core import (
    PLAN,
    PLAN_DIGEST,
    ROOT,
    canonical,
    instant,
    losses,
    number,
    predict,
    require,
    sha,
    stamp,
    uid,
    window,
)
from .sports import fixture_id

BOARD = "PROSPECTIVE_LEADERBOARD.md"
SEED = PLAN["receipt_sha256"]


def implementation():
    src = [
        *sorted(Path(__file__).parent.glob("*.py")),
        ROOT / "scripts/prospective_predict_and_score.py",
    ]
    return sha(canonical({f.name: sha(f.read_bytes()) for f in src}))


def batch_name(issued):
    return instant(issued).strftime("%Y%m%dT%H%M%SZ.jsonl")


def split(key):
    kind, raw = key.split(":")
    require(kind in PLAN["limits"], "未登記來源")
    if kind == "football":
        require(re.fullmatch("[a-f0-9]{32}", raw), "比賽鍵無效")
    else:
        uid(raw)
    return kind, raw


def verify_forecast(row, now):
    feed, key = split(row["key"])
    t = instant(row["due"])
    lo, hi = window(now)
    info = row["evidence"]
    require(
        lo <= t <= hi and row == predict(feed, key, t, info), "機率、路線或時距不符"
    )
    if feed == "football":
        require(
            info["league"] in PLAN["leagues"]
            and re.fullmatch("[0-9]{4}", info["season"])
            and len(info["teams"]) == 2
            and all(
                re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9 .'&()-]{0,49}", s)
                for s in info["teams"]
            )
            and fixture_id(info["season"], info["league"], info["teams"]) == key,
            "聯賽身分不符",
        )
        return
    age = (now - instant(info["updated"])).total_seconds()
    require(age >= 0, "報價來自未來")
    if feed == "metaculus":
        require(
            lo <= instant(info["close"]) <= t and uid(info["question"]),
            "結算前窗口不足",
        )
        return
    cfg = PLAN["gamma"]
    require(age <= cfg["max_age_minutes"] * 60 and uid(info["parent"]), "報價過期")
    if feed == "polymarket":
        require(
            number(info["volume24h"]) >= cfg["min_volume_24h"]
            and cfg["min_side"] - 1e-12 <= row["p"] <= 1 - cfg["min_side"] + 1e-12
            and re.fullmatch("0x[0-9a-f]{64}", info["condition"]),
            "市場不合資格",
        )
        prices = [(info["bid"], info["quote"], info["ask"])]
        spread = cfg["spread"]
    else:
        require(
            len(set(info["markets"])) == 3
            and len(set(info["teams"])) == 2
            and all(uid(i) for i in info["teams"] + info["markets"])
            and len(info["codes"]) == 2
            and all(re.fullmatch("[A-Z0-9]{2,5}", c) for c in info["codes"]),
            "三項市場或球隊不明",
        )
        prices = zip(info["bids"], info["quote"], info["asks"], strict=True)
        spread = PLAN["epl"]["max_spread"]
    require(
        all(0 < b <= p <= a < 1 and a - b <= spread + 1e-9 for b, p, a in prices),
        "價格區間異常",
    )


def result(f, final, now):
    """正式作廢與時間異常公開列出，沒有二元結果就不產生損失。"""
    y = final["y"]
    status = final["status"]
    feed, _ = split(f["key"])
    require(instant(f["due"]) <= now, "預定時刻未到")
    reason = None
    if feed in {"polymarket", "metaculus"}:
        t = instant(final["settled"])
        require(t <= now, "結果時刻晚於本批")
        if t <= instant(f["issued"]):
            reason = "發布前已結算"
        if y is None:
            require(
                status
                in {
                    "void",
                    "invalid",
                    "annulled",
                    "ambiguous",
                    "canceled",
                    "cancelled",
                },
                "無作廢證據",
            )
        elif feed == "metaculus":
            require(status == ("yes" if y else "no"), "未取得明確結算")
        else:
            require(status == "resolved", "市場尚未確認")
    elif y is not None:
        h, a = final["goals"]
        require(
            status == "FT"
            and all(type(n) is int and 0 <= n <= 99 for n in (h, a))
            and y == int(h > a),
            "缺完場比分",
        )
    else:
        require(status in {"cancelled", "rescheduled"}, "無賽程變更證據")
    if y is None:
        reason = "已改期" if status == "rescheduled" else "官方作廢或含糊"
    body = {
        "kind": "resolution",
        "key": f["key"],
        "forecast_sha256": f["sha256"],
        "evidence": final,
    }
    if reason:
        return dict(**body, void=reason)
    b, ll = losses(f["p"], y)
    b0, ll0 = losses(f["p0"], y)
    return dict(
        **body,
        brier=round(b, 12),
        logloss=round(ll, 12),
        brier0=round(b0, 12),
        logloss0=round(ll0, 12),
    )


@dataclass
class Book:
    tip: str = SEED
    issued: str = ""
    forecasts: dict = field(default_factory=dict)
    results: dict = field(default_factory=dict)
    parents: set = field(default_factory=set)
    batches: list = field(default_factory=list)

    def pending(self):
        return [f for k, f in self.forecasts.items() if k not in self.results]

    def select(self, fresh):
        # 先對本次可見的完整集合排名及截樣，再去除已發布的鍵。
        # 同一批次重試不得補入排名更低的未選者。
        parents = set()
        out = []
        for feed, limit in PLAN["limits"].items():
            items = fresh.get(feed, [])
            if feed != "polymarket":
                items = sorted(items, key=lambda f: (f["due"], f["key"]))
            counts = Counter(f["key"] for f in items)
            n = 0
            for r in items:
                if n >= limit:
                    break
                k = r["key"]
                if counts[k] != 1:
                    continue
                if feed == "polymarket":
                    parent = r["evidence"]["parent"]
                    if parent in parents:
                        continue
                    parents.add(parent)
                n += 1
                if k not in self.forecasts and (
                    feed != "polymarket" or parent not in self.parents
                ):
                    out.append(r)
        return out

    def prepare(self, fresh, settled, now, metadata):
        added = self.select(fresh)
        resolved = [result(self.forecasts[k], settled[k], now) for k in sorted(settled)]
        if not added and not resolved:
            return None
        batch = {
            "kind": "batch",
            "v": 1,
            "plan": PLAN_DIGEST,
            "frozen": PLAN["frozen_sha256"],
            "implementation": implementation(),
            "new": len(added),
            "resolved": len(resolved),
            "observations": metadata,
        }
        lines = []
        prev = self.tip
        for event in [batch, *resolved, *added]:
            entry = dict(event, issued=stamp(now), prev=prev)
            prev = sha(canonical(entry))
            lines.append(canonical(dict(entry, sha256=prev)) + b"\n")
        raw = b"".join(lines)
        checked = copy.deepcopy(self)
        checked.accept(raw, batch_name(stamp(now)))
        return raw, checked

    def accept(self, raw, name):
        require(0 < len(raw) < 1_000_000 and raw.endswith(b"\n"), "存證截斷或過大")
        lines = raw.splitlines(keepends=True)
        require(len(lines) > 1, "不可建立空批次")
        counts = Counter()
        for n, line in enumerate(lines):
            row = json.loads(line)
            require(line == canonical(row) + b"\n", "非規範化 JSONL")
            digest = row.pop("sha256")
            prev = row["prev"]
            require(prev == self.tip and digest == sha(canonical(row)), "雜湊鏈中斷")
            self.tip = digest
            issued = row.pop("issued")
            row.pop("prev")
            if n == 0:
                require(
                    row["kind"] == "batch"
                    and row["v"] == 1
                    and row["plan"] == PLAN_DIGEST
                    and row["frozen"] == PLAN["frozen_sha256"]
                    and re.fullmatch("[a-f0-9]{64}", row["implementation"])
                    and issued > self.issued
                    and name == batch_name(issued)
                    and row["new"] + row["resolved"] == len(lines) - 1,
                    "批次標頭或順序有異",
                )
                self.issued = issued
                now = instant(issued)
                require(
                    stamp(now) == issued
                    and instant(row["observations"]["started"]) <= now,
                    "發布與取樣順序錯誤",
                )
                batch = row
                continue
            require(issued == self.issued, "行內時間不一致")
            key = row["key"]
            feed, _ = split(key)
            if n <= batch["resolved"]:
                require(
                    key in self.forecasts and key not in self.results,
                    "沒有預測或已結算",
                )
                require(
                    row == result(self.forecasts[key], row["evidence"], now),
                    "結果、損失或對應雜湊錯誤",
                )
                self.results[key] = dict(row, issued=issued, sha256=digest)
            else:
                require(key not in self.forecasts, "重複發布")
                counts[feed] += 1
                require(counts[feed] <= PLAN["limits"][feed], "超過單批樣本上限")
                verify_forecast(row, now)
                if feed == "polymarket":
                    parent = row["evidence"]["parent"]
                    require(parent not in self.parents, "母題已預測")
                    self.parents.add(parent)
                self.forecasts[key] = dict(row, issued=issued, sha256=digest)
        self.batches.append(
            {
                "name": name,
                "tip": self.tip,
                "sha256": sha(raw),
                "new": batch["new"],
                "resolved": batch["resolved"],
            }
        )


def load(folder, gate):
    book = Book()
    require(
        folder.resolve() == folder
        and (folder / "prospective").resolve() == folder / "prospective",
        "禁止符號連結",
    )
    for p in sorted((folder / "prospective").glob("*.jsonl")):
        require(p.resolve() == p and p.stat().st_size < 1_000_000, "存證路徑或大小異常")
        book.accept(p.read_bytes(), p.name)
    if gate.get("first_batch"):
        require(
            book.batches and gate["first_batch"] == book.batches[0],
            "首次存證與 G4 不符",
        )
    return book
