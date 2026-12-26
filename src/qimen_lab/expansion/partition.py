"""新資料族的受控切分。只寫一次。普通訓練入口只接受發現區。"""

from __future__ import annotations

import hashlib
import json
import stat
from pathlib import Path
from tempfile import TemporaryDirectory

import numpy as np
import pandas as pd

from ..data.common import ROOT, stable_bytes, store
from ..data.splits import RESTRICT, encode, load
from ..vault import CLAIM, FROZEN, RECEIPT, ensure, sha256
from . import fetch
from .outcomes import CAL, DOB, PLAN, TASKS, benchmark_tables, participants

SECTIONS = ("discovery", "oot", "confirmation")
DIR = RESTRICT / "life_panels"
PUBLIC = ROOT / "data/discovery/domains"
MANIFEST = PUBLIC / "manifest.json"
TIME = PLAN["time"]


def guard():
    s = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    ensure(
        s["stage"] == "Stage 4"
        and s.get("substage") == "Stage 4.5"
        and s.get("unseal_hold") is True
        and s["unseal_count"] == 0
        and s["vault_sealed"]
        and not any((ROOT / f).exists() for f in (CLAIM, RECEIPT, FROZEN)),
        "不在第 4.5 階段保管期",
    )


def cuts(values, n, initial, minimum):
    """依累計人數選最接近的分界，絕不切開年段。每一個驗證窗至少一個完整年段。"""
    years, sizes = np.unique(values, return_counts=True)
    if len(years) < minimum + n:
        raise ValueError("完整曆期不足")
    targets = np.linspace(initial, 1, n + 1)[:-1]
    cum = sizes.cumsum() / sizes.sum()
    anchors = []
    lo = minimum - 1
    for j, goal in enumerate(targets):
        hi = len(years) - n + j
        best = lo + int(np.argmin(np.abs(cum[lo:hi] - goal)))
        anchors.append(int(years[best + 1]))
        lo = best + 1
    return anchors


def partition(d):
    ensure(
        d.uid.is_unique and d.family.isin(["status", "timing", "dated"]).all(),
        "人員識別衝突",
    )
    out = d.copy()
    out["fold"] = -9
    boundaries = {}
    for kind, take, scope in [
        ("birth", d.family == "status", DOB),
        ("calendar", d.family != "status", CAL),
    ]:
        lo, mid, last, hi = scope
        a = d.loc[take, "band"].to_numpy()
        ensure(np.all((a >= lo) & (a < hi)), "時段超出分區")
        cut = cuts(a[a < mid], TIME["outer"], TIME["initial_share"], 4) + [mid, last]
        out.loc[take, "fold"] = np.searchsorted(cut, a, side="right") - 1
        boundaries[kind] = cut
    ensure(out.fold.between(-1, 5).all(), "分區不完整")
    return out, boundaries


def indices(d):
    fold = d.fold.to_numpy()
    ensure(set(fold) == set(range(-1, 4)), "非開發時間窗")
    for j in range(TIME["outer"]):
        tr = np.flatnonzero(fold < j)
        te = np.flatnonzero(fold == j)
        check_forward(d, tr, te)
        yield tr, te


def inner(d, train):
    bands = d.band.to_numpy()[train]
    cut = cuts(bands, 3, 0.4, 1)
    ix = np.searchsorted(cut, bands, side="right")
    for i in range(1, 4):
        a, b = train[ix < i], train[ix == i]
        check_forward(d, a, b)
        yield a, b


def check_forward(d, train, test):
    a, b = d.iloc[train], d.iloc[test]
    ensure(
        len(a) > 0
        and len(b) > 0
        and a.block.max() < b.block.min()
        and a.band.max() < b.band.min()
        and set(a.uid).isdisjoint(b.uid),
        "組別或曆期交疊",
    )


def path(task, part, root=DIR):
    ensure(task in TASKS and part in SECTIONS, "未註冊任務或分區")
    return root / part / f"{task}.parquet"


def profiles(d):
    dev = d[d.fold < 4]
    oot = d[d.fold == 4]
    reasons = []
    if dev.band.nunique() < TIME["min_blocks"] or dev[dev.fold < 0].band.nunique() < 4:
        reasons.append("內窗曆期不足")
    if len(dev) < TIME["min_discovery"] or (dev.fold < 0).sum() < TIME["min_initial"]:
        reasons.append("發現區或初段人數不足")
    if set(dev.fold) != set(range(-1, 4)):
        reasons.append("四個外窗未齊")
    if len(oot) < TIME["min_oot"]:
        reasons.append("時外人數不足")
    if dev.y.nunique() < 2:
        reasons.append("發現區只有一類記錄")
    if not reasons:
        for train, _ in indices(dev):
            list(inner(dev, train))
    return reasons


def split():
    guard()
    ensure(
        not DIR.exists() and not MANIFEST.exists() and fetch.LOCK.exists(),
        "分區已存在或來源未鎖定",
    )
    cohort, summary = participants()
    old = set(load("occupation").uid) | set(load("wikidata").uid)
    overlap = old & set(cohort.uid)
    summary["old_discovery_overlap"] = len(overlap)
    cohort = cohort[~cohort.uid.isin(overlap)].copy()
    cohort, boundaries = partition(cohort)
    seen = cohort.set_index("uid").fold
    spec = {}
    panel_count = {}
    ensure(not fetch.OUT.is_symlink() and fetch.OUT.is_dir(), "原始來源無效")
    with TemporaryDirectory(dir=RESTRICT) as tmp:
        target = Path(tmp) / "panels"
        for task, before, frame in benchmark_tables(cohort):
            ensure(
                np.array_equal(seen.loc[frame.uid].to_numpy(), frame.fold.to_numpy()),
                "跨任務時間窗不一致",
            )
            result = profiles(frame)
            parts = {}
            for k, d in zip(
                SECTIONS,
                (frame[frame.fold < 4], frame[frame.fold == 4], frame[frame.fold == 5]),
                strict=True,
            ):
                blob = encode(d.reset_index(drop=True))
                p = path(task, k, target)
                store(p, blob)
                p.chmod(0o400 if k == "discovery" else 0)
                parts[k] = dict(
                    rows=len(d),
                    bytes=len(blob),
                    sha256=hashlib.sha256(blob).hexdigest(),
                    first=int(d.block.min()) if len(d) else None,
                    last=int(d.block.max()) if len(d) else None,
                )
            spec[task] = dict(parts=parts, before=before, n=len(frame), excluded=result)
            panel_count[task] = [parts[k]["rows"] for k in SECTIONS]
        ensure(set(spec) == set(TASKS), "任務未全")
        result = dict(
            raw_sha256=sha256(fetch.LOCK),
            protocol_sha256=sha256(ROOT / "configs/domains_protocol.json"),
            sampling_sha256=sha256(ROOT / "configs/domains_sampling.json"),
            boundaries=boundaries,
            overlap=0,
            summary=summary,
            assignments=len(cohort),
            datasets=spec,
        )
        target.rename(DIR)
    store(MANIFEST, stable_bytes(result) + b"\n")
    fetch.OUT.chmod(0)
    validate()
    return panel_count


def metadata():
    m = json.loads(MANIFEST.read_bytes())
    ensure(
        m["raw_sha256"] == sha256(fetch.LOCK)
        and m["protocol_sha256"] == sha256(ROOT / "configs/domains_protocol.json")
        and m["sampling_sha256"] == sha256(ROOT / "configs/domains_sampling.json"),
        "事件規約異動",
    )
    return m


def active():
    return [k for k, v in metadata()["datasets"].items() if not v["excluded"]]


def validate():
    m = metadata()
    ensure(
        not fetch.OUT.is_symlink() and stat.S_IMODE(fetch.OUT.stat().st_mode) == 0,
        "新來源尚未隔離",
    )
    ensure(set(m["datasets"]) == set(TASKS), "分區名冊異動")
    for k, x in m["datasets"].items():
        for section, v in x["parts"].items():
            p = path(k, section)
            ensure(
                p.is_file()
                and not p.is_symlink()
                and p.stat().st_nlink == 1
                and p.stat().st_size == v["bytes"]
                and stat.S_IMODE(p.stat().st_mode)
                == (0o400 if section == "discovery" else 0),
                "分區權限或大小異常",
            )
            if section == "discovery":
                ensure(sha256(p) == v["sha256"], "發現區異動")
    return sha256(MANIFEST)


def discovery(task):
    p = path(task, "discovery")
    ensure(
        not p.is_symlink()
        and p.resolve().is_relative_to(DIR)
        and sha256(p) == metadata()["datasets"][task]["parts"]["discovery"]["sha256"],
        "發現區摘要不符",
    )
    d = pd.read_parquet(p)
    ensure(d.uid.is_unique and d.fold.between(-1, 3).all(), "發現區欄位異常")
    return d
