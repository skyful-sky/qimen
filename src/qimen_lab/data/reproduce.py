"""重建匿名來源。既有確認集一旦鎖定，程式只校驗公開分區及隔離檔的狀態。"""

from __future__ import annotations
import json

from .common import ROOT
from . import feeds, fomc, market, metaculus, occupations, wikidata


def fetch(names, offline=False):
    from .splits import verify, verify_public, local_custody

    state = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    if not local_custody():
        for name in names:
            if name in ("metaculus", "venues", "cura"):
                print(name, "原始來源不隨 Git 複本發行")
                continue
            print(
                name,
                verify_public(name)["parts"]["discovery"]["rows"],
                "發現區校驗完成",
            )
        return
    if state["stage"] != "Stage 1" or state.get("discovery_sealed"):
        for name in names:
            if name in ("metaculus", "venues"):
                continue
            print(
                name, verify(name)["parts"]["discovery"]["rows"], "公開分區與權限核驗"
            )
        return
    handled = set()
    for name in names:
        if name in ("annual", "wikidata"):
            if "wikidata" not in handled:
                wikidata.collect(offline)
                handled.add("wikidata")
        elif name == "occupation":
            occupations.collect(offline)
        elif name == "market":
            if not offline:
                market.collect()
            print("歷史報價", market.snapshot()[1])
        elif name == "metaculus":
            print("歷史共識審核", metaculus.collect(offline))
        elif name in ("fomc", "football", "east_asian", "venues", "cura", "quake"):
            if name not in handled:
                feeds.fetch(name, offline)
            if name == "fomc":
                fomc.collect(offline)
            if name == "football" and "venues" not in handled:
                feeds.fetch("venues", offline)
                handled.add("venues")
        else:
            raise ValueError("未知來源")
        handled.add(name)
