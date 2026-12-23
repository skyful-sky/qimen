"""第一階段的資料保管。原始來源只在切分器開放時處理，後續僅核對權限與大小。"""

from __future__ import annotations
import json
import stat
from .common import ROOT, RAW, store
from .splits import OPEN, NAMES, RESTRICT, verify, sha

PROTECTED = (
    "wikidata",
    "occupations",
    "cura",
    "east_asian",
    "football",
    "markets",
    "meta",
    "quake",
    "fomc",
)
CUSTODY = OPEN / "manifest_sha256.json"


def _rollup():
    records = {}
    for name in NAMES:
        meta = verify(name)
        off = (RESTRICT if name == "cura" else OPEN) / "offsets" / f"{name}.parquet"
        reports = ROOT / "reports/baselines" / f"{name}.json"
        records[name] = dict(
            rows={k: e["rows"] for k, e in meta["parts"].items()},
            manifest=sha((OPEN / "manifests" / f"{name}.json").read_bytes()),
            baseline=sha(reports.read_bytes()),
            offsets=sha(off.read_bytes()),
        )
    return dict(
        datasets=records,
        protected_raw=PROTECTED,
        sampling={
            p.name: sha(p.read_bytes())
            for p in sorted((ROOT / "configs").glob("*.sha256.json"))
        },
    )


def close_sources():
    state = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    if state["stage"] != "Stage 1" or state.get("discovery_sealed"):
        raise PermissionError("第一階段資料已關閉")
    if CUSTODY.exists():
        raise FileExistsError("不得覆蓋已建立清單")
    manifest = _rollup()
    for n in PROTECTED:
        p = RAW / n
        if not p.is_dir() or p.is_symlink():
            raise ValueError("缺少待隔離來源")
    for n in PROTECTED:
        (RAW / n).chmod(0)
    store(
        CUSTODY,
        (
            json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode(),
    )
    return check_sources()


def check_sources():
    # 不開啟任一結果保留檔。所有已核驗來源摘要都應保持一致。
    expected = json.loads(CUSTODY.read_bytes())
    actual = _rollup()
    if (
        not expected["sampling"].items() <= actual["sampling"].items()
        or expected["datasets"] != actual["datasets"]
    ):
        raise ValueError("分割、來源或預測已改變")
    if list(PROTECTED) != expected["protected_raw"]:
        raise ValueError("保護範圍變更")
    for n in PROTECTED:
        p = RAW / n
        if p.is_symlink() or not p.is_dir() or stat.S_IMODE(p.stat().st_mode) != 0:
            raise PermissionError("含終期紀錄的來源尚未鎖定")
    return sha(CUSTODY.read_bytes())
