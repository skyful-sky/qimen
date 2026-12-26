"""第 4.5 階段僅准申領新增來源的開放時外段。終期需另有第 5 階段憑證。"""

from __future__ import annotations

import gc
import hashlib
import io
import stat
import subprocess
from datetime import UTC, datetime

import numpy as np
import pandas as pd

from ..data.common import ROOT
from ..research.custody import head, read_json, require_pushed
from ..vault import CLAIM, FROZEN, RECEIPT, ensure, sha256, write_once
from .evaluation import commitment, evaluate
from .execution import PROGRAM, check, output, pack, read, registered_open, version
from .execution import write_once as save_exclusive
from .learning import predict, view
from .partition import DIR, MANIFEST, active, discovery, guard, metadata, path, validate
from .protocol import FREEZE, LEDGER, count, registered, total

STATE = ROOT / "state/PROJECT_STATE.json"
ALLOWED = ("oot", "confirmation")
ROOTS = (
    "src",
    "configs",
    "scripts",
    "models/expansion",
    "reports/expansion/oof",
    "reports/expansion/domain_clock.json",
    "data/features/domains",
    "data/discovery/domains",
    "experiments/forking_paths_ledger.jsonl",
    "pyproject.toml",
    "package.json",
    "package-lock.json",
)
LOCK = {"oot": FREEZE, "confirmation": ROOT / FROZEN}


def ticket(name, part, pred=False):
    ensure(part in ALLOWED and name in registered(), "保管分區或來源錯誤")
    return ROOT / f"state/domains_{part}" / (name + ("_pred" if pred else "") + ".json")


def inputs():
    files = (
        subprocess.check_output(["git", "ls-files", "-z", "--", *ROOTS], cwd=ROOT)
        .decode()
        .split("\0")
    )
    return sorted(k for k in files if k and ROOT / k != FREEZE)


def manifest():
    """鎖檔產生前必須先推送所有權重與推論程式。"""
    require_pushed()
    registered_open()
    ensure(not FREEZE.exists(), "已有鎖檔")
    names = inputs()
    ensure(
        set(PROGRAM) <= set(names) and str(LEDGER.relative_to(ROOT)) in names,
        "鎖定範圍有缺漏",
    )
    files = {}
    for k in names:
        p = ROOT / k
        ensure(not p.is_symlink() and p.resolve().is_relative_to(ROOT), "拒絕連結")
        files[k] = sha256(p)
    datasets = {}
    for n in active():
        ensure(
            not ticket(n, "oot").exists() and not output(n, "oot").exists(),
            "已有時外結果",
        )
        m, r = check(n)
        vals = {
            kind: str(output(n, kind).relative_to(ROOT)) for kind in ("model", "oof")
        }
        ensure(set(vals.values()) <= files.keys(), "缺少權重或折外紀錄")
        datasets[n] = dict(
            **vals,
            training=m["n"],
            oof_n=r["n"],
            last=m["last_block"],
            tests=count(registered()[n]),
        )
    return dict(
        phase="Stage 4.5",
        train_git_sha=head(),
        program=version(),
        family_size=total(),
        files=files,
        datasets=datasets,
        manifest_sha256=sha256(MANIFEST),
        excluded=sorted(set(registered()) - set(active())),
    )


def freeze():
    m = manifest()
    write_once(FREEZE, m)
    return sha256(FREEZE)


def verify_current():
    guard()
    validate()
    require_pushed()
    ref = read_json(FREEZE)
    ensure(
        read_json(STATE)["gates"]["G2-C"]["expansion"]["oot_lock_sha256"]
        == sha256(FREEZE),
        "時外鎖檔與狀態不同",
    )
    ensure(
        ref["phase"] == "Stage 4.5"
        and set(ref["datasets"]) == set(active())
        and ref["program"] == version()
        and ref["family_size"] == total()
        and ref["manifest_sha256"] == sha256(MANIFEST),
        "來源、程式或分母異動",
    )
    ensure(set(inputs()) == set(ref["files"]), "鎖定範圍有變")
    for k, digest in ref["files"].items():
        p = ROOT / k
        ensure(
            not p.is_symlink()
            and p.resolve().is_relative_to(ROOT)
            and sha256(p) == digest,
            "時外程式或輸出異動",
        )
    ensure(
        subprocess.run(
            ["git", "merge-base", "--is-ancestor", ref["train_git_sha"], "HEAD"],
            cwd=ROOT,
        ).returncode
        == 0,
        "訓練版本非祖先",
    )
    return ref


def guard_final():
    s = read_json(STATE)
    ensure(
        s["stage"] == "Stage 5"
        and s.get("unseal_hold") is False
        and s["vault_sealed"]
        and s["unseal_count"] == 0
        and (ROOT / CLAIM).is_file()
        and not (ROOT / RECEIPT).exists(),
        "終期不可用",
    )
    rec = read_json(ROOT / CLAIM)
    ensure(
        rec["git_sha"] == head()
        and rec["frozen_sha256"] == sha256(ROOT / FROZEN) == s["frozen_sha256"],
        "終期版本不一致",
    )


def _claim_read(name, part, revision, digest):
    """先落盤申領，明文在記憶體內核對。即使讀取失敗也不可重試。"""
    ensure(part in ALLOWED and name in active(), "不允許的申領")
    if part == "oot":
        guard()
        ensure(
            read_json(STATE)["gates"]["G2-C"]["expansion"].get("oot_lock_sha256")
            == digest
            and not output(name, "oot").exists(),
            "開放區時外未鎖定或已評分",
        )
    else:
        guard_final()
    meta = metadata()["datasets"][name]["parts"][part]
    claim = ticket(name, part)
    ensure(
        not claim.exists()
        and not ticket(name, part, True).exists()
        and meta["rows"] > 0,
        "已申領或無資料",
    )
    ensure(revision == head() and digest == sha256(LOCK[part]), "申領版本有變")
    p = path(name, part)
    ensure(
        p.resolve() == DIR / part / p.name
        and not p.is_symlink()
        and p.stat().st_nlink == 1
        and p.stat().st_size == meta["bytes"]
        and stat.S_IMODE(p.stat().st_mode) == 0,
        "申領路徑或權限異常",
    )
    rec = dict(
        source=name,
        part=part,
        git_sha=revision,
        freeze_sha256=digest,
        data_sha256=meta["sha256"],
        rows=meta["rows"],
        utc=datetime.now(UTC).isoformat(),
    )
    claim.parent.mkdir(parents=True, exist_ok=True)
    write_once(claim, rec)
    try:
        p.chmod(0o400)
        data = p.read_bytes()
    finally:
        p.chmod(0)
    ensure(hashlib.sha256(data).hexdigest() == meta["sha256"], "申領區資料異動")
    d = pd.read_parquet(io.BytesIO(data))
    ensure(
        d.uid.is_unique
        and len(d) == meta["rows"]
        and d.block.min() == meta["first"]
        and d.block.max() == meta["last"]
        and (d.fold == (4 if part == "oot" else 5)).all(),
        "時間或人員分區有誤",
    )
    ensure(set(d.uid).isdisjoint(discovery(name).uid), "訓練與保留分區人員重疊")
    return d, rec


def forecast(name, d, model):
    ensure(
        "y" not in d
        and set(d)
        <= {
            "uid",
            "date",
            "sex",
            "region",
            "multi",
            "age",
            "event_year",
            "band",
            "block",
            "fold",
        },
        "推論輸入含禁欄",
    )
    t = view(name, d)
    ix = np.arange(len(d))
    pred, attrs, units = predict(t, model, ix)
    control, _, null = predict(t, model, ix, placebo=True)
    return (
        t,
        (ix, pred, control, units, null, attrs, [(ix, model["tree"])]),
        commitment(pred, control, units, null, attrs),
    )


def rehearse(name):
    """在發現區的欄位上檢查序列化推論介面，不計算重代入成績。"""
    model, _ = check(name)
    d = discovery(name).drop(columns=["y"]).iloc[:32]
    return forecast(name, d, model)[-1]


def _score(name, part, revision, digest):
    model = read(output(name, "model"))
    meta = metadata()["datasets"][name]["parts"][part]
    ensure(meta["rows"] > 0 and meta["first"] > model["last_block"], "無合法時間差")
    d, rec = _claim_read(name, part, revision, digest)
    y = d.pop("y")
    t, args, stamp = forecast(name, d, model)
    write_once(
        ticket(name, part, True),
        dict(
            **rec, prediction_sha256=stamp, predicted_utc=datetime.now(UTC).isoformat()
        ),
    )
    t.frame = t.frame.assign(y=y)
    report = evaluate(t, *args)
    ensure(report["prediction_sha256"] == stamp, "評分前後機率不符")
    report.update(freeze_sha256=digest, model_sha256=sha256(output(name, "model")))
    return report


def confirm():
    """由推送後的時外鎖檔開始，逐任務一次。"""
    m = verify_current()
    revision = head()
    digest = sha256(FREEZE)
    for name in active():
        ensure(
            not ticket(name, "oot").exists() and not output(name, "oot").exists(),
            "時外已申領",
        )
        ensure(
            m["datasets"][name]["last"]
            < metadata()["datasets"][name]["parts"]["oot"]["first"],
            "時段衝突",
        )
        rehearse(name)
    for name in active():
        print("開放區時外", name, flush=True)
        r = _score(name, "oot", revision, digest)
        save_exclusive(output(name, "oot"), pack(r))
        gc.collect()
    validate()


def final_once(name):
    guard_final()
    ensure(name in active(), "終期任務不可用")
    if not metadata()["datasets"][name]["parts"]["confirmation"]["rows"]:
        return None
    return _score(name, "confirmation", head(), sha256(ROOT / FROZEN))
