"""只給歷史外應消融使用。訓練、推論和評估分別把缺測者退回原參照。"""

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
import pandas as pd

from ..data.common import ROOT
from ..research.sparse import Design, fit
from ..research.statistics import prob

LOCK = ROOT / "configs/telemetry.lock.json"
TYPES = {"football": ("weather", "kp"), "quake": ("kp",), "fomc": ("kp",), "market": ()}
BASES = {"T0": "T0", "R2": "R2-standard"}


@dataclass
class Observation:
    design: Design
    available: np.ndarray


@lru_cache(2)
def indexed(key):
    if key not in ("weather", "kp"):
        raise ValueError("未登記的環境量測")
    meta = json.loads(LOCK.read_bytes())[key]
    p = ROOT / "data/telemetry" / (key + ".parquet")
    if hashlib.sha256(p.read_bytes()).hexdigest() != meta["table_sha256"]:
        raise ValueError("環境量測索引變更")
    return meta, pd.read_parquet(p).to_numpy(dtype=np.int16)


def geocoded(lat, lon):
    return (
        np.isfinite(lat + lon)
        & (abs(lat) <= 90)
        & (abs(lon) <= 180)
        & ((lat != 0) | (lon != 0))
    )


def at_times(key, ts, lat, lon):
    meta, raw = indexed(key)
    valid = geocoded(lat, lon)
    if key == "kp":
        # 資料列時間是三小時區間起點，取最近已結束的完整格。
        i = (ts - meta["utc_start"]) // 10800 - 1
        valid &= (i >= 8) & (i < len(raw))
        ix = np.clip(i, 8, len(raw) - 1)
        curr, prev, day = [raw[ix - k, 0] for k in (0, 1, 8)]
        vals = np.column_stack(
            [
                curr >= 15,
                curr - prev >= 6,
                prev - curr >= 6,
                curr - day >= 9,
                (curr / 27) * np.cos(np.deg2rad(lat)),
            ]
        )
    else:
        # ERA5 在整點給出瞬時壓力、風速及前一小時降水量，不以後續小時插值。
        i = (ts - meta["utc_start"]) // 3600
        lookup = {
            tuple(p): j
            for j, row in enumerate(meta["locations"])
            for p in row["grounds"]
        }
        j = np.array([lookup.get(k, -1) for k in zip(lat, lon, strict=True)], dtype=int)
        w = raw[np.clip(i, 0, len(raw) - 1), np.maximum(j, 0)]
        valid &= (j >= 0) & (i >= 0) & (i < len(raw)) & (w != 255)
        vals = np.column_stack([(w >> k) & 1 for k in range(5)])
    vals[~valid, :] = 0
    return Observation(Design.plain(vals), valid)


def measurements(name, d):
    if not TYPES[name]:
        return {}
    return {
        k: at_times(
            k, d.ts.to_numpy(dtype=np.int64), d.lat.to_numpy(), d.lon.to_numpy()
        )
        for k in TYPES[name]
    }


def train_isolated(data, tr, y, base):
    out = {}
    for kind, obs in data.items():
        use = obs.available[tr]
        for key, label in BASES.items():
            fit_model = fit(
                obs.design,
                tr[use],
                y[use],
                base[label][use],
                [kind] * 5,
                np.ones(5, bool),
            )
            out[f"ENV-{kind}-{key}"] = dict(
                ref=label,
                kind=kind,
                n=int(use.sum()),
                coef=fit_model["coef"],
                bias=fit_model["bias"],
                gap=fit_model["gap"],
            )
    return out


def isolated_predictions(data, frozen, idx, pred):
    out = {}
    for name, m in frozen.items():
        obs = data[m["kind"]]
        use = obs.available[idx]
        p = prob(pred[m["ref"]]).copy()
        p[use] = obs.design.predict(m, idx[use], p[use])
        out[name] = p
    return out
