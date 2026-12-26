"""登記後才可啟動的發現區實驗。程式、預案及來源摘要固定，完成的任務不得覆寫。"""

from __future__ import annotations

import gc
import hashlib
import json
import os
from pathlib import Path

import numpy as np
import zstandard as zstd

from ..data.common import ROOT
from ..ledger import read_events
from ..research.execution import dump
from ..vault import ensure, sha256
from .evaluation import evaluate
from .learning import crossfit, predict, view
from .partition import MANIFEST, active, discovery, guard, metadata, validate
from .protocol import FREEZE, LEDGER, MODELS, REPORT, entries, registered

PROGRAM = [
    "configs/domain_learning.json",
    "configs/domain_polarities.json",
    "configs/domain_rules.json",
    "configs/domain_trials.json",
    "configs/domains_protocol.json",
    "configs/domains_sampling.json",
    "configs/domain_clock.lock.json",
    "configs/learning_plan.json",
    "data/features/domains/clock.zst",
    "reports/expansion/domain_clock.json",
    *[
        f"src/qimen_lab/{module}.py"
        for module in (
            "expansion/baseline",
            "expansion/protocol",
            "expansion/matrix",
            "expansion/outcomes",
            "expansion/learning",
            "expansion/evaluation",
            "expansion/partition",
            "expansion/execution",
            "research/models",
            "research/evaluation",
            "research/astronomy",
            "research/controls",
            "research/statistics",
            "research/sparse",
            "research/study",
            "natal/domain_clock",
            "natal/domain_rules",
            "fusion/stack",
            "fusion/audit",
        )
    ],
]


def version():
    items = {n: sha256(ROOT / n) for n in PROGRAM}
    items["manifest"] = sha256(MANIFEST)
    return hashlib.sha256(dump(items)).hexdigest()


def write_once(path: Path, blob: bytes):
    ensure(len(blob) < 10_000_000, "超過單檔上限")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(blob)
        stream.flush()
        os.fsync(stream.fileno())


def pack(obj):
    blob = dump(obj)
    return zstd.ZstdCompressor(level=12, write_checksum=True).compress(blob)


def read(path):
    ensure(
        path.is_file() and not path.is_symlink() and path.stat().st_size < 10_000_000,
        "壓縮檔異常",
    )
    return json.loads(
        zstd.ZstdDecompressor().decompress(
            path.read_bytes(), max_output_size=24_000_000
        )
    )


def output(name, kind):
    ensure(name in registered() and kind in {"model", "oof", "oot"}, "未知研究輸出")
    dir_ = MODELS if kind == "model" else REPORT / kind
    return dir_ / f"{name}.json.zst"


def registered_open():
    guard()
    validate()
    ensure(not FREEZE.exists(), "已到時外鎖定點")
    planned = {e["exp_id"]: e for e in read_events(LEDGER) if e["track"] == "G45-Eval"}
    for key, track, desc, part, event, _ in entries():
        r = planned.pop(key)
        ensure(
            (r["track"], r["hypothesis"], r["split_used"], r["event"])
            == (track, desc, part, event),
            "登記不符或已結案",
        )
    ensure(not planned, "有未對位登記")
    for key in ("OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "OMP_NUM_THREADS"):
        ensure(os.environ.get(key) == "1", f"請設定 {key}=1")


def check(name, *, code=True):
    src, out = output(name, "model"), output(name, "oof")
    m, r = read(src), read(out)
    cfg = registered()[name]
    d = metadata()["datasets"][name]["parts"]["discovery"]
    ensure(
        m["source"] == r["source"] == name
        and m["n"] == d["rows"]
        and m["last_block"] == d["last"],
        "模型切分不符",
    )
    ensure(
        r["model_sha256"] == sha256(src)
        and r["program"] == m["program"]
        and (not code or r["program"] == version()),
        "訓練後程式或權重異動",
    )
    ensure(
        len(r["folds"]) == 4
        and all(len(q) == 3 for q in m["inner"].values())
        and set(r["models"]) == set(cfg["predictions"]) | set(cfg["pairs"])
        and set(r["rules"]) == {k for v in cfg["units"].values() for k in v},
        "結果未覆蓋預案",
    )
    return m, r


def execute(name):
    ensure(name in active() and not FREEZE.exists(), "資料或階段未達訓練條件")
    mpath, rpath = output(name, "model"), output(name, "oof")
    if mpath.exists() and rpath.exists():
        check(name)
        print(name, "已有同版輸出，跳過", flush=True)
        return
    ensure(not mpath.exists() and not rpath.exists(), "不完整的發現區輸出")
    print(name, "載入發現區", flush=True)
    mark = version()
    t = view(name, discovery(name), training=True)
    model, folds, payload = crossfit(t)
    model["program"] = mark
    compressed = pack(model)
    recovered = json.loads(zstd.ZstdDecompressor().decompress(compressed))
    ix = np.arange(min(60, len(t.frame)))
    # 重建只看機率是否一致，不以發現區內擬合成績作取捨。
    for placebo in (False, True):
        a = predict(t, model, ix, placebo=placebo)
        b = predict(t, recovered, ix, placebo=placebo)
        ensure(
            all(
                np.allclose(x[k], v, atol=1e-12, rtol=0)
                for x, y in zip(a[:2], b[:2], strict=True)
                for k, v in y.items()
            )
            and np.array_equal(a[2], b[2]),
            "機率重建不一致",
        )
    report = evaluate(t, *payload)
    report.update(
        model_sha256=hashlib.sha256(compressed).hexdigest(), program=mark, folds=folds
    )
    data = pack(report)
    ensure(mark == version(), "執行時版本已變")
    write_once(mpath, compressed)
    write_once(rpath, data)
    check(name)
    print(
        name,
        "完成",
        report["n"],
        "項目",
        len(report["models"]) + len(report["rules"]),
        flush=True,
    )


def run(names=None):
    registered_open()
    work = active() if names is None else names
    ensure(len(work) == len(set(work)) and set(work) <= set(active()), "任務名冊錯誤")
    for name in work:
        execute(name)
        gc.collect()
