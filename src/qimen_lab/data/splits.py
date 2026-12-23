"""先按時間與群組分割，再隔離兩個確認期。裝載發現集不必存取任一封存標籤。"""

from __future__ import annotations

import hashlib
import io
import json
import stat

import numpy as np
import pandas as pd

from .common import ROOT, OPEN, store
from . import natal, dynamic, fomc

PLAN = json.loads((ROOT / "configs/validation_plan.json").read_bytes())
SPEC = PLAN["split"]
NATAL = ("wikidata", "cura", "east_asian", "annual", "occupation")
DYNAMIC = ("football", "market", "quake", "fomc")
NAMES = NATAL + DYNAMIC
RESTRICT = ROOT / "data/restricted"
SEALED = ROOT / "data/confirmation"


def get_source(name):
    if name == "occupation":
        from .occupations import clean

        return clean()
    if name in NATAL:
        return getattr(natal, name)()
    if name in ("football", "quake"):
        return getattr(dynamic, name)()
    if name == "fomc":
        return fomc.clean()
    if name == "market":
        from .market import clean

        return clean()
    raise ValueError("未知來源")


def partition_key(d, name):
    if name == "annual":
        return d.event_year
    if name in NATAL:
        return d.date // 10000
    t = pd.to_datetime(d.ts, unit="s", utc=True)
    if name == "quake":
        return t.dt.year * 100 + t.dt.month
    if name == "football":
        return (d.ts // 86400 + 3) // 7
    return d.ts // 86400


def quantiles(blocks):
    counts = blocks.value_counts().sort_index()
    return blocks.map((counts.cumsum() - counts * 0.5) / len(blocks))


def initial(name):
    return SPEC["initial_training"]["natal" if name in NATAL else name]


def allocate(d, name):
    if not d.uid.is_unique or d.uid.isna().any():
        raise ValueError("人或事件鍵不唯一")
    d = d.copy()
    d["block"] = partition_key(d, name)
    by = ["date", "uid"] if name in NATAL else ["ts", "uid"]
    d = d.sort_values(by, ignore_index=True)
    if name == "annual":
        d["fold"] = (d.date // 10000).map(lambda y: natal.landmark(y)[1])
        lo, mid, hi = (
            d[d.fold < 4].copy(),
            d[d.fold == 4].copy(),
            d[d.fold == 5].copy(),
        )
        if not lo.block.max() < mid.block.min() <= mid.block.max() < hi.block.min():
            raise ValueError("年度風險集時段重疊")
        return lo, mid, hi
    mask = quantiles(d.block) < 1 - SPEC["sealed_share"]
    early = d[mask].copy()
    tail = d[~mask].copy()
    start = initial(name)
    n = SPEC["outer_folds"]
    limits = np.linspace(start, 1 - SPEC["open_oot_share"], n + 1)
    early["fold"] = np.searchsorted(limits, quantiles(early.block), side="right") - 1
    dev = early[early.fold < n].copy()
    oot = early[early.fold == n].copy()
    tail["fold"] = n + 1
    if (
        set(dev.fold) != set(range(-1, n))
        or not dev.block.max() < oot.block.min() <= oot.block.max() < tail.block.min()
    ):
        raise ValueError("時間分界或至少一個驗證窗有誤")
    if (
        name == "market"
        and pd.concat([dev, oot, tail]).groupby("parent").block.nunique().max() != 1
    ):
        raise ValueError("關聯市場跨時間窗")
    return dev, oot, tail


def folds(d, inner=False):
    """回傳位置索引。外層與內層均只用嚴格在前的已知結果。"""
    f = d.fold.to_numpy()
    n = SPEC["outer_folds"]
    if inner:
        n = SPEC["inner_folds"]
        f = (
            np.searchsorted(
                np.linspace(0.45, 1, n + 1)[:-1], quantiles(d.block), side="right"
            )
            - 1
        )
    for k in range(n):
        test = f == k
        train = f < k
        if not test.any():
            continue
        if "settled" in d:
            train &= d.settled.to_numpy() < d.ts.to_numpy()[test].min()
        if (
            not train.any()
            or d.block.to_numpy()[train].max() >= d.block.to_numpy()[test].min()
        ):
            raise ValueError("非嚴格時間向前")
        yield np.flatnonzero(train), np.flatnonzero(test)


def path(name, part):
    if name not in NAMES or part not in ("discovery", "oot", "confirmation"):
        raise ValueError("未知分區")
    base = {
        "discovery": OPEN if name != "cura" else RESTRICT,
        "oot": RESTRICT / "oot",
        "confirmation": SEALED,
    }
    return base[part] / (name + ".parquet")


def manifest_path(name):
    if name not in NAMES:
        raise ValueError("未知資料集")
    return OPEN / "manifests" / f"{name}.json"


def encode(d):
    buf = io.BytesIO()
    d.to_parquet(
        buf, engine="pyarrow", compression="zstd", compression_level=9, index=False
    )
    return buf.getvalue()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def schema_guard(d):
    ban = {
        "name",
        "aliases",
        "description",
        "alt_names",
        "biography",
        "dod",
        "cause",
        "token",
        "question",
        "answer",
    }
    if not ban.isdisjoint({s.lower() for s in d}):
        raise ValueError("資料出現不應保留的文字或識別欄")


def build(name):
    state = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    if state["stage"] != "Stage 1":
        raise PermissionError("只可於第一階段封裝")
    files = [path(name, k) for k in ("discovery", "oot", "confirmation")]
    if any(p.exists() for p in files[1:]):
        raise FileExistsError("不能覆蓋隔離中的確認期")
    d, audit = get_source(name)
    schema_guard(d)
    df = allocate(d, name)
    checks = {
        "dataset": name,
        "cleaning": audit,
        "parts": {},
        "unit": "risk_year" if name == "annual" else SPEC["unit"].get(name, "year"),
    }
    blobs = []
    for k, part, p in zip(("discovery", "oot", "confirmation"), df, files):
        blob = encode(part)
        blobs.append(blob)
        checks["parts"][k] = dict(
            rows=len(part),
            bytes=len(blob),
            sha256=sha(blob),
            first_block=int(part.block.min()),
            last_block=int(part.block.max()),
            groups=int(
                part.parent.nunique() if name == "market" else part.uid.nunique()
            ),
            folds={
                str(a): int(b) for a, b in part.fold.value_counts().sort_index().items()
            },
        )
    manifest = manifest_path(name)
    if manifest.exists() and json.loads(manifest.read_bytes()) != checks:
        raise ValueError("資料版本不符")
    for i, (p, blob) in enumerate(zip(files, blobs)):
        store(p, blob)
        p.chmod(0 if i else 0o600)
    store(
        manifest,
        (
            json.dumps(checks, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
        ).encode(),
    )
    return checks


def verify(name):
    meta = json.loads(manifest_path(name).read_bytes())
    for part, r in meta["parts"].items():
        p = path(name, part)
        if not p.is_file() or p.is_symlink() or p.stat().st_size != r["bytes"]:
            raise ValueError("缺少檔案或大小異常")
        if part == "discovery":
            if sha(p.read_bytes()) != r["sha256"]:
                raise ValueError("發現區摘要不符")
        elif stat.S_IMODE(p.stat().st_mode) != 0:
            raise PermissionError("確認區未隔離")
    return meta


def verify_public(name):
    """在沒有保管權的 Git 複本上，僅驗證有發行權的發現區檔案。"""
    meta = json.loads(manifest_path(name).read_bytes())
    p = path(name, "discovery")
    if (
        p.is_symlink()
        or not p.is_file()
        or sha(p.read_bytes()) != meta["parts"]["discovery"]["sha256"]
    ):
        raise ValueError("公開檔案缺少或摘要不符")
    return meta


def local_custody():
    return (
        SEALED.exists() or (ROOT / "data/vault_sealed/vault_answers.parquet").exists()
    )


def load(name):
    if local_custody():
        verify(name)
    else:
        verify_public(name)
    d = pd.read_parquet(path(name, "discovery"))
    schema_guard(d)
    return d
