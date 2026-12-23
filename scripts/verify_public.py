"""在 Git 複本離線核查可發布的機率、分數、分組與公開摘要。拒絕將缺失資料視為通過。"""

from __future__ import annotations
import json
from hashlib import sha256
import numpy as np
import pandas as pd

from qimen_lab.data.splits import OPEN, ROOT, NAMES, manifest_path, verify_public, folds
from qimen_lab.research.statistics import metrics
from qimen_lab.data.dynamic import paired


def require(ok, label):
    if not ok:
        raise ValueError(label)


def verify():
    custody = json.loads((OPEN / "manifest_sha256.json").read_bytes())["datasets"]
    printed = []
    for name in NAMES:
        spec = custody[name]
        report = ROOT / f"reports/baselines/{name}.json"
        require(
            sha256(report.read_bytes()).hexdigest() == spec["baseline"], "基準摘要有異"
        )
        require(
            sha256(manifest_path(name).read_bytes()).hexdigest() == spec["manifest"],
            "來源清單有異",
        )
        if name == "cura":
            print("CURA 核驗來源及基準摘要，原表使用條款不允許附發個人資料。")
            continue
        verify_public(name)
        d = pd.read_parquet(OPEN / f"{name}.parquet")
        require(d.uid.is_unique, "事件鍵重複")
        for tr, te in folds(d):
            require(d.block.iloc[tr].max() < d.block.iloc[te].min(), "外窗時間不符")
            for a, b in folds(d.iloc[tr], inner=True):
                require(
                    d.block.iloc[tr[a]].max() < d.block.iloc[tr[b]].min(),
                    "內窗時間不符",
                )
        if name == "quake":
            d = paired(d)
        off = OPEN / f"offsets/{name}.parquet"
        require(sha256(off.read_bytes()).hexdigest() == spec["offsets"], "機率檔有異")
        o = pd.read_parquet(off)
        require(o.uid.equals(d.uid) and o.fold.equals(d.fold), "順序不符")
        if name == "quake":
            require(o.ts.equals(d.ts), "配對時刻不符")
        ix = d.fold >= 0
        result = metrics(d.y[ix], o.p0[ix], o.p0[ix])
        before = json.loads(report.read_bytes())["T0-Stat"]
        for key in result:
            require(
                np.isclose(before[key], result[key], rtol=1e-10, atol=1e-12),
                "指標不符 " + key,
            )
        print(name, result["n"], "分區、機率及各項評分一致")
        printed.append(name)
    return printed


if __name__ == "__main__":
    verify()
