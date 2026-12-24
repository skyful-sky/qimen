"""無須隔離區保管權，重建生日去重索引及核對已發行的命理特徵。"""

from hashlib import sha256
import json
import numpy as np
import pandas as pd
from qimen_lab.data.splits import ROOT, NATAL, path, verify_public
from qimen_lab.natal.matrix import table
from qimen_lab.natal.moments import births
from qimen_lab.vault import ensure


def check(name):
    ensure(name in NATAL, "未登記來源")
    meta = json.loads((ROOT / f"reports/natal/{name}_tables.json").read_bytes())
    folder = ROOT / "data/features"
    prefix = folder / name
    if name == "cura":
        ensure(
            not any(r["distributed"] for r in meta.values())
            and not any(folder.glob("cura*")),
            "受限資料不應對外輸出",
        )
        return
    verify_public(name)
    for f, r in meta.items():
        p = folder / f
        ensure(
            p.parent == folder
            and not p.is_symlink()
            and sha256(p.read_bytes()).hexdigest() == r["sha256"],
            "矩陣摘要有誤",
        )
    d = pd.read_parquet(path(name, "discovery"))
    x = pd.read_parquet(str(prefix) + "_atlas.parquet")
    sky = pd.read_parquet(str(prefix) + "_sky.parquet")
    idx = pd.read_parquet(str(prefix) + "_index.parquet").key
    ensure(
        len(d) == len(idx)
        and len(sky) == len(x)
        and list(x.columns) == [r.rule_id for r in table().rules],
        "身分或標籤欄不得出現在盤面",
    )
    keys = {}
    first = [keys.setdefault(b, len(keys)) for b in births(d)]
    ensure(
        np.array_equal(first, idx) and len(keys) == len(x), "生日、性別、觀察年未對位"
    )
    ensure(
        np.max(abs(x.to_numpy())) <= 24 and np.isfinite(sky.to_numpy()).all(),
        "特徵數值異常",
    )
    ensure(all(str(a) == "int8" for a in x.dtypes), "應為定點整數")
    ensure(
        not np.any(x.loc[:, table().mask("QM")].to_numpy()), "日級資料不能有出生奇門"
    )
    if name != "annual":
        ensure(
            not np.any(x.loc[:, table().mask("YS", "DY")].to_numpy()),
            "非年度資料不能有歲運",
        )
    print(name, len(d), len(keys), x.shape[1], sky.shape[1])


if __name__ == "__main__":
    for name in NATAL:
        check(name)
