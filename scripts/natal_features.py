"""發現區去重特徵採 1/24 整數及單精度星曆，限用檔案僅存摘要。"""

import argparse
from hashlib import sha256
import json

import numpy as np
import pandas as pd

from qimen_lab.data.common import ROOT, store
from qimen_lab.data.splits import NATAL, load, encode
from qimen_lab.natal.matrix import table, discovery_grid
from qimen_lab.natal.native import CACHE
from qimen_lab.research.astronomy import natal_data, terms


def run(name):
    d = load(name)
    x, first = natal_data(d)
    if not np.isfinite(x).all() or x.shape[1] != (121 if name == "cura" else 119):
        raise ValueError("星曆欄位異常")
    cols = (
        terms()
        + (["altitude"] if name == "cura" else [])
        + ["cycle_year", "cycle_month", "cycle_day"]
        + (["cycle_hour"] if name == "cura" else [])
    )
    sky = pd.DataFrame(x, columns=cols)
    outfile = CACHE / f"sky_{name}.npz"
    np.savez_compressed(outfile, x=x, rows=first)
    print(name, "星曆", len(x), flush=True)
    grid = discovery_grid(name, d)
    if not np.array_equal(grid.rows, first):
        raise ValueError("輸入鍵次序不符")
    mean = grid.mean()
    scaled = np.rint(mean * 24).astype(np.int8)
    if not np.allclose(mean, scaled / 24, atol=1e-6):
        raise ValueError("整數壓縮誤差")
    frame = pd.DataFrame(scaled, columns=[r.rule_id for r in table().rules])
    folder = ROOT / "data/features"
    files = {}
    for key, part in (
        ("atlas", frame),
        ("sky", sky),
        ("index", pd.DataFrame({"key": first})),
    ):
        blob = encode(part)
        filename = f"{name}_{key}.parquet"
        if name != "cura":
            store(folder / filename, blob)
        files[filename] = dict(
            rows=len(part),
            columns=part.shape[1],
            sha256=sha256(blob).hexdigest(),
            distributed=name != "cura",
        )
    store(
        ROOT / f"reports/natal/{name}_tables.json",
        (json.dumps(files, indent=2) + "\n").encode(),
    )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("sources", nargs="+", choices=NATAL)
    for name in p.parse_args().sources:
        run(name)
