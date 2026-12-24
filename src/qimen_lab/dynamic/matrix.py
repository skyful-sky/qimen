"""動態矩陣的輸入白名單。不允許按賽果、震級、配對順序或結算時間造欄。"""

import json
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from types import SimpleNamespace

import numpy as np
import pandas as pd

from ..data.common import store
from ..data.splits import ROOT, encode
from ..research.astronomy import raw_indices, sky
from ..research.sparse import Design
from ..research.study import Study
from .catalog import TARGET, table
from .clocks import clock
from .predicates import facts
from .telemetry import measurements

COLUMNS = {
    "football": ("league", "season", "closing", "lat", "lon"),
    "market": ("quote", "opened"),
    "quake": ("uid", "ms", "lat", "lon"),
    "fomc": ("lag", "momentum", "volatility", "lat", "lon"),
}


def blind_frame(name, d):
    fields = ["block", "fold", "ts", *COLUMNS[name]]
    x = d[fields].copy()
    if x.ts.isna().any() or (name == "market" and (x.opened > x.ts).any()):
        raise ValueError("缺少有效預測時刻")
    if "lat" in x and not x.lat.isna().equals(x.lon.isna()):
        raise ValueError("地點缺一軸")
    return x


def ordinary(name, d):
    keys = {
        "football": ["league", "closing"],
        "market": ["quote"],
        "quake": ["lat", "lon"],
        "fomc": ["lag", "momentum", "volatility"],
    }
    z = d[keys[name]].to_numpy(float)
    t = d.ts.to_numpy() / 86400
    return np.column_stack(
        [z, t / 365.25, np.sin(2 * np.pi * t / 365.25), np.cos(2 * np.pi * t / 365.25)]
    )


def modes(name):
    return [
        "standard",
        "zhirun",
        "maoshan",
        "yin",
        "minute",
        "jieqi",
        "number",
        "zi",
        "minus24",
        "boundary",
        "opened" if name == "market" else "apparent",
    ]


def inputs(name, x):
    for row in x.itertuples(index=False):
        lon = getattr(row, "lon", None)
        loc = () if lon is None or not np.isfinite(lon) else (row.lat, lon)
        yield (
            (row.ts, lon if loc else None, getattr(row, "ms", 0)),
            loc,
            getattr(row, "opened", None),
        )


def rows(name, x):
    choices = modes(name)
    n = len(x)
    book = table()
    arrays = {k: np.empty((n, len(book.rules)), np.int8) for k in choices}
    arrays["boundary"] = np.empty((3 * n, len(book.rules)), np.int8)
    astro = []

    @lru_cache(maxsize=50000)
    def vector(t, key="standard"):
        return book.vector(facts(t, key))

    @lru_cache(maxsize=50000)
    def physics(args, loc):
        ts, lon, ms = args
        t = datetime.fromtimestamp(int(ts), UTC) + timedelta(milliseconds=int(ms))
        base = clock(name, *args)
        values = sky(t, *loc)
        if name == "football" and not loc:
            values.append(np.nan)
        return values + raw_indices(base.local, base.reference, True)

    for i, (args, loc, opened) in enumerate(inputs(name, x)):
        main = clock(name, *args)
        for key in choices:
            if key == "minus24":
                arrays[key][i] = vector(clock(name, *args, delta=-86400))
            elif key == "apparent":
                arrays[key][i] = vector(clock(name, *args, apparent=True))
            elif key == "opened":
                arrays[key][i] = vector(clock(name, opened, None))
            elif key == "boundary":
                arrays[key][i * 3 : i * 3 + 3] = [
                    vector(clock(name, *args, delta=k)) for k in (-900, 0, 900)
                ]
            else:
                arrays[key][i] = vector(main, key)
        astro.append(physics(args, loc))
    vector.cache_clear()
    physics.cache_clear()
    return arrays, np.array(astro, dtype=np.float32)


def compact(name, array):
    return encode(pd.DataFrame(array, columns=[r.rule_id for r in table().rules]))


def features_path(name):
    return ROOT / f"data/features/dynamic/{name}.parquet"


def dynamic_study(name, d, *, discovery=False):
    plan = json.loads((ROOT / "configs/dynamic_trials.json").read_bytes())[name]
    x = blind_frame(name, d)
    book = table()
    a, astro = rows(name, x)
    if discovery:
        path = features_path(name)
        blob = compact(name, a["standard"])
        if path.exists() and path.read_bytes() != blob:
            raise ValueError("發現區盤面不可改寫")
        if not path.exists():
            store(path, blob)
    designs = {k: Design.plain(v) for k, v in a.items() if k != "boundary"}
    if not np.array_equal(a["boundary"][1::3], a["standard"]):
        raise ValueError("邊界積分未對位")
    g = SimpleNamespace(
        x=a["boundary"],
        weight=np.tile([0.25, 0.50, 0.25], len(d)),
        ptr=np.arange(len(d) + 1) * 3,
    )
    designs["boundary"] = Design(
        (np.add.reduceat(g.weight[:, None] * g.x, g.ptr[:-1], axis=0)).astype(
            np.float32
        ),
        np.arange(len(d)),
        g,
    )
    classic = {
        "R1-" + k: book.classical(a["standard"], TARGET[name], v)
        for k, v in plan["fixed"].items()
    }
    classic["R1-Minute"] = book.classical(
        a["minute"], TARGET[name], plan["fixed"]["Qimen"]
    )
    masks = {"no-aux": ~book.mask("LN", "LY", "QD")}
    return Study(
        name,
        d,
        plan,
        book,
        ordinary(name, x),
        astro,
        designs,
        classic,
        masks,
        dict(
            telemetry=measurements(name, x),
            pairs={k: tuple(v) for k, v in plan["pairs"].items()},
        ),
    )
