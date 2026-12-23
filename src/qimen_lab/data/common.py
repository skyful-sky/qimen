"""固定抽樣、資料來源及不可變更的下載校驗紀錄。"""

from __future__ import annotations
import gzip
import hashlib
import json
from pathlib import Path
import time

import requests

ROOT = Path(__file__).resolve().parents[3]
RAW = ROOT / "data/raw/open"
OPEN = ROOT / "data/discovery"
CONFIG = json.loads((ROOT / "configs/zone1_design.json").read_bytes())
SEED = CONFIG["seed"]
HEADERS = {
    "User-Agent": "QimenLabResearch/0.1 (https://github.com/skyful-sky/qimen; public data)"
}


def anonymize(source, value):
    return hashlib.sha256((source + "|" + str(value)).encode()).hexdigest()[:24]


def stable_bytes(obj):
    return json.dumps(
        obj, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    ).encode()


def store(path, blob):
    path.parent.mkdir(parents=True, exist_ok=True)
    stage = path.with_suffix(path.suffix + ".tmp")
    stage.write_bytes(blob)
    stage.replace(path)


def get_bytes(url, *, params=None, timeout=90, limit=15_000_000, attempts=3):
    for i in range(attempts):
        try:
            with requests.get(
                url, params=params, timeout=(10, timeout), headers=HEADERS, stream=True
            ) as r:
                if r.status_code == 429:
                    pause = r.headers.get("Retry-After", "60")
                    time.sleep(int(pause) if pause.isdigit() else 60)
                    continue
                r.raise_for_status()
                blob = r.raw.read(limit + 1, decode_content=True)
                if not 0 < len(blob) <= limit or b"SPARQL-QUERY: queryStr=" in blob:
                    raise ValueError("超限、空檔或不完整串流")
                return blob
        except (requests.RequestException, ValueError, OSError) as e:
            if (
                i == attempts - 1
                or isinstance(e, requests.HTTPError)
                and e.response.status_code in (400, 401, 403, 404, 410)
            ):
                raise
            time.sleep(2 ** (i + 1))
    raise TimeoutError("來源要求限流")


def download(key, url, offline=False, **kwargs):
    path = RAW / key
    if not path.exists() and not offline:
        blob = get_bytes(url, **kwargs)
        store(path, blob)
    return path.read_bytes()


def archive(source, blobs):
    """鍵為可還原的查詢或 URL。變更須明確分版，不能靜默漂移。"""
    audit = ROOT / "configs" / f"{source}.sha256.json"
    sums = {k: hashlib.sha256(v).hexdigest() for k, v in blobs.items()}
    if audit.exists() and json.loads(audit.read_bytes()) != sums:
        raise ValueError(f"上游 {source} 已變更，請保持原版本")
    store(
        audit,
        (
            json.dumps(sums, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
        ).encode(),
    )


def compress(obj):
    return gzip.compress(stable_bytes(obj), compresslevel=6, mtime=0)
