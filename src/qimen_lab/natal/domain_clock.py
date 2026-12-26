"""全宮命盤的日級積分點。只依生日網格、性別與時支生成，完全不輸入人物和結果。"""

from __future__ import annotations

import json
import subprocess
from datetime import datetime, time
from hashlib import sha256

import numpy as np

from ..calendar import GAN, ZHI
from ..data.common import ROOT, stable_bytes, store
from ..sources import check_engine
from ..ziwei import sanhe
from .almanac import CYCLE, solar
from .catalog import SANHE
from .moments import asdate
from .ziwei_features import SIHUA, lunar_year

HOUSES = (
    "命宮",
    "兄弟",
    "夫妻",
    "子女",
    "財帛",
    "疾厄",
    "遷移",
    "僕役",
    "官祿",
    "田宅",
    "福德",
    "父母",
)
TAGS = "祿權科忌"
BANK = ROOT / "data/features_cache/domain_clock"
SHARED = 65
WIDTH = SHARED * 2 + 12 + 40 + 6
CACHE_INPUTS = (
    "src/qimen_lab/natal/domain_clock.py",
    "src/qimen_lab/natal/almanac.py",
    "src/qimen_lab/natal/ziwei_features.py",
    "src/qimen_lab/ziwei.py",
    "scripts/domain_tianji.ts",
    "scripts/natal_memo.ts",
    "package-lock.json",
    "configs/sources.lock.json",
    "pyproject.toml",
)


def signature():
    h = sha256()
    for path in CACHE_INPUTS:
        h.update((ROOT / path).read_bytes())
    return h.hexdigest()


def tianji(keys):
    check_engine(ROOT, "ziwei-doushu")
    p = subprocess.run(
        [
            "node",
            "--conditions=react-server",
            "--import",
            "tsx",
            "scripts/domain_tianji.ts",
        ],
        input=stable_bytes(keys),
        capture_output=True,
        cwd=ROOT,
        timeout=max(90, len(keys)),
    )
    if p.returncode:
        raise RuntimeError("天紀結構排盤未完成")
    x = np.asarray(json.loads(p.stdout), dtype=np.int16)
    if x.shape != (len(keys), SHARED):
        raise ValueError("天紀欄位不完整")
    return x


def mainstream(day, hour, sex):
    c = sanhe(asdate(day), hour, "male" if sex == 1 else "female")
    byhouse = {}
    from_age = [-1] * 12
    stems = [-1] * 12
    stars = {}
    for label, p in c["palaces"].items():
        b = ZHI.index(label)
        byhouse[p["name"]] = (b, set(p["stars"]), bool(p["major"]))
        a, z = p["ages"]
        if z - a != 9:
            raise ValueError("大限不滿十年")
        from_age[b] = a
        stems[b] = GAN.index(p["stem"])
        stars.update({s: b for s in p["stars"] if s in SANHE})
    mutations = {v: stars[k] for k, v in c["mutagens"].items()}
    row = [byhouse[h] for h in HOUSES]
    return (
        [b for b, _, _ in row]
        + from_age
        + [mutations[k] for k in TAGS]
        + [
            int(bool(p.intersection(names)))
            for names in (SANHE[14:20], SANHE[20:])
            for _, p, _ in row
        ]
        + [int(a) for _, _, a in row]
        + [ZHI.index(c["body_palace"])]
        + stems
        + [stars[k] for group in SIHUA for k in group]
    )


def pillars(day, hour):
    t = datetime.combine(asdate(day), time(hour * 2))
    e = solar(t).getLunar().getEightChar()
    codes = [CYCLE.index(a) for a in (e.getYear(), e.getMonth(), e.getDay())]
    for sex in (1, 2):
        yun = e.getYun(int(sex == 1))
        yield codes + [
            yun.getStartSolar().getYear() - t.year,
            1 if yun.isForward() else -1,
            t.year - lunar_year(day),
        ]


def validate(x):
    if x.ndim != 4 or x.shape[1:] != (2, 12, WIDTH):
        raise ValueError("全年積分點維度有異")
    for start in (0, SHARED):
        c = x[..., start : start + SHARED]
        if not (
            np.all((c[..., 0, None] - np.arange(12)) % 12 == c[..., :12])
            and np.all((0 <= c[..., 24:28]) & (c[..., 24:28] < 12))
            and np.all(np.diff(np.sort(c[..., 12:24], axis=-1), axis=-1) == 10)
            and np.isin(c[..., 28:64], [0, 1]).all()
            and np.isin(c[..., 64], np.arange(12)).all()
        ):
            raise ValueError("原盤宮位、四化或大限有異")
    if not (
        np.isin(x[..., 130:142], np.arange(10)).all()
        and np.isin(x[..., 142:182], np.arange(12)).all()
        and np.isin(x[..., 182:185], np.arange(60)).all()
        and np.isin(x[..., 185], np.arange(13)).all()
        and np.isin(x[..., 186], [-1, 1]).all()
        and np.isin(x[..., 187], [0, 1]).all()
    ):
        raise ValueError("月柱、大運或飛星鎖定欄超界")
    return x


def build(ds):
    """按日期、性別、時支排序，兩個引擎獨立計算，不以其中一方覆蓋另一方。"""
    keys = [(int(d), h, s) for d in ds for s in (1, 2) for h in range(12)]
    a = tianji(keys)
    b = np.asarray([mainstream(*k) for k in keys])
    c = (
        np.asarray([[list(pillars(int(d), h)) for h in range(12)] for d in ds])
        .transpose(0, 2, 1, 3)
        .reshape(-1, 6)
    )
    v = np.column_stack([a, b, c]).reshape(len(ds), 2, 12, WIDTH)
    return validate(v).astype(np.int8)


def annual_bank(y, *, save=False):
    from ..expansion.fetch import days

    ds = [int(v.strftime("%Y%m%d")) for v in days(y)]
    key = sha256(stable_bytes([ds, signature()])).hexdigest()
    path = BANK / (key + ".bin")
    if not path.exists():
        if not save:
            raise FileNotFoundError("須先生成日格排盤")
        block = build(ds)
        blob = block.tobytes()
        store(path, blob)
    blob = path.read_bytes()
    x = validate(np.frombuffer(blob, dtype=np.int8).reshape(len(ds), 2, 12, WIDTH))
    return ds, x, sha256(blob).hexdigest()
