"""鎖定明宇判準程式及資料表。只容許原版相同提交、指定副檔名和路徑。"""

import json
import re

from ..sources import read_manifest, obtain, check_engine


def extra(root, offline=True):
    rows = json.loads((root / "configs/natal_sources.lock.json").read_bytes())
    pinned = next(
        r["revision"] for r in read_manifest(root) if r["repo"] == "Brhiza/mingyu"
    )
    seen = set()
    for r in rows:
        path = r["path"]
        if not (
            r["repo"] == "Brhiza/mingyu"
            and r["revision"] == pinned
            and re.fullmatch(r"src/(core|systems)/[a-z0-9/-]+\.(ts|json)", path)
            and 0 < r["bytes"] < 900000
            and re.fullmatch("[0-9a-f]{64}", r["sha256"])
            and path not in seen
        ):
            raise ValueError("明宇附錄來源不符")
        seen.add(path)
        obtain(root, r, offline=offline)
    return check_engine(root, "mingyu") / "src/systems/bazi"
