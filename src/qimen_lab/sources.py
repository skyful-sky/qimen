"""釘選上游檔案。僅傳回檔案路徑及摘要，不把來源內容寫入日誌。"""

from __future__ import annotations

import hashlib
import json
import re
import time
from pathlib import Path, PurePosixPath

REPOS = {
    "ChenJiangxi/BaziQA",
    "shunshi-ai/fate-bench",
    "Renhuai123/ziwei-doushu",
    "ChiShengChen/bazaar-of-fates",
    "Brhiza/mingyu",
    "kentang2017/kinliuren",
    "kentang2017/kinqimen",
    "SylarLong/iztro",
    "Renhuai123/nishi-ziwei-biji",
}


def read_manifest(root: Path) -> list[dict]:
    records = json.loads((root / "configs/sources.lock.json").read_bytes())
    unique = set()
    for r in records:
        rel = PurePosixPath(r["path"])
        key = r["repo"], r["path"]
        if (
            r["repo"] not in REPOS
            or key in unique
            or rel.is_absolute()
            or ".." in rel.parts
            or not re.fullmatch(r"[A-Za-z0-9_./-]+", r["path"])
            or not re.fullmatch("[a-f0-9]{40}", r["revision"])
            or not re.fullmatch("[a-f0-9]{64}", r["sha256"])
            or not 0 <= r["bytes"] < 4_000_000
            or "celebrity" in r["path"].lower()
            or (
                r["repo"] == "Renhuai123/nishi-ziwei-biji"
                and not re.fullmatch(r"zuizhong/(P[0-9]{2}|index)\.html", r["path"])
            )
            or rel.suffix in {".zst", ".zip", ".gz"}
        ):
            raise ValueError("來源清單有重複、超限或不安全的路徑")
        unique.add(key)
    return records


def verify(blob: bytes, spec: dict) -> None:
    if len(blob) != spec["bytes"] or hashlib.sha256(blob).hexdigest() != spec["sha256"]:
        raise ValueError(f"來源校驗失敗 {spec['repo']}/{spec['path']}")


def obtain(root: Path, spec: dict, offline: bool = False) -> Path:
    if spec["repo"] in {"ChenJiangxi/BaziQA", "shunshi-ai/fate-bench"}:
        require_packaging(root)
    base = root / "data/raw"
    f = base / spec["repo"].split("/")[1] / spec["path"]
    if not f.resolve().is_relative_to(base.resolve()) or f.is_symlink():
        raise ValueError("來源檔案越界")
    if f.exists() or offline:
        verify(f.read_bytes(), spec)
        return f
    import requests

    url = f"https://raw.githubusercontent.com/{spec['repo']}/{spec['revision']}/{spec['path']}"
    for trial in range(3):
        try:
            with requests.get(url, timeout=(10, 40), stream=True, allow_redirects=False) as response:
                response.raise_for_status()
                if response.status_code != 200:
                    raise ValueError(f"拒絕轉址 {url}")
                data = response.raw.read(spec["bytes"] + 1, decode_content=True)
                verify(data, spec)
            f.parent.mkdir(parents=True, exist_ok=True)
            with f.open("xb") as fp:
                fp.write(data)
            return f
        except requests.RequestException:
            if trial == 2:
                raise
            time.sleep(2**trial)
    raise RuntimeError("來源下載未完成")


def check_engine(root: Path, name: str) -> Path:
    files = [r for r in read_manifest(root) if r["repo"].endswith("/" + name)]
    if not files or name in {"BaziQA", "fate-bench"}:
        raise ValueError("非引擎來源")
    for spec in files:
        obtain(root, spec, offline=True)
    return root / "data/raw" / name


def require_packaging(root: Path):
    state = json.loads((root / "state/PROJECT_STATE.json").read_bytes())
    if (
        state["stage"] != "Stage 0"
        or state["vault_materialized"]
        or not state["vault_sealed"]
        or state["unseal_count"] != 0
        or (root / "data/vault_sealed/manifest_sha256.json").exists()
    ):
        raise PermissionError("競賽來源僅限首次封裝")
