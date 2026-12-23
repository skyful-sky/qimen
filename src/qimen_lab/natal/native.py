"""原生規則子程序。磁碟快取只在本機，輸入鍵為盤面資料。"""

import hashlib
import json
import sqlite3
import subprocess
from itertools import batched

from ..data.common import ROOT, stable_bytes
from ..sources import check_engine
from .sources import extra

CACHE = ROOT / "data/features_cache"
TS = {"tianji": ["tianji", "memo"], "mingyu": ["mingyu"]}


def _check(which):
    if which == "tianji":
        check_engine(ROOT, "ziwei-doushu")
    elif which == "mingyu":
        extra(ROOT)
    else:
        raise ValueError("不允許的批次引擎")


def bridge(which, rows, *, native=False):
    _check(which)
    cmd = [
        "node",
        "--conditions=react-server",
        "--import",
        "tsx",
        f"scripts/natal_{which}.ts",
    ]
    if native:
        cmd.append("--no-memo")
    result = subprocess.run(
        cmd,
        cwd=ROOT,
        input=stable_bytes(rows),
        capture_output=True,
        check=False,
        timeout=max(60, len(rows)),
    )
    if result.returncode:
        raise RuntimeError(f"{which} 批次失敗，禁止輸出逐人輸入")
    out = json.loads(result.stdout)
    if which == "mingyu":
        if len(out["names"]) != 71 or len(out["annual"]) != 50:
            raise ValueError("星煞詞表數量不符")
        if len(out["data"]) != len(rows):
            raise ValueError("明宇盤數不符")
    elif len(out) != len(rows):
        raise ValueError("天紀盤數不符")
    return out


def cache_file(which):
    _check(which)
    files = ["package-lock.json", "configs/sources.lock.json"]
    files.append(
        "configs/tianji_conditions.json"
        if which == "tianji"
        else "configs/natal_sources.lock.json"
    )
    files.extend(f"scripts/natal_{m}.ts" for m in TS[which])
    ver = hashlib.sha256(b"".join((ROOT / p).read_bytes() for p in files)).hexdigest()[
        :16
    ]
    return CACHE / f"{which}-{ver}.sqlite"


def populate(which, keys, *, progress=False):
    """以輸入鍵去重後計算，可由中斷點接續。上游版本變更時作廢。"""
    filename = cache_file(which)
    CACHE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with sqlite3.connect(filename) as db:
        db.execute(
            "create table if not exists charts(k blob primary key, v blob not null) without rowid"
        )
        wanted = {stable_bytes(k): k for k in keys}
        for (key,) in db.execute("select k from charts"):
            wanted.pop(key, None)
        n = len(wanted)
        if progress:
            print(which, "待算", n, flush=True)
        for group in batched(sorted(wanted), 3000):
            result = bridge(which, [wanted[k] for k in group])
            if which == "mingyu":
                result = result["data"]
            db.executemany(
                "insert into charts values (?,?)",
                ((k, stable_bytes(row)) for k, row in zip(group, result, strict=True)),
            )
            db.commit()
            n -= len(group)
            if progress:
                print(which, "餘", n, flush=True)
    db.close()


def values(which, keys):
    need = {stable_bytes(k): k for k in keys}
    filename = cache_file(which)
    if not filename.exists():
        raise ValueError("缺少本機排盤")
    result = {}
    with sqlite3.connect(f"file:{filename}?mode=ro", uri=True) as db:
        for k, v in db.execute("select k,v from charts"):
            if k in need:
                result[need[k]] = json.loads(v)
    db.close()
    if len(result) != len(need):
        raise ValueError("缺少本機排盤鍵")
    return result
