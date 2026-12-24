"""日級資料依每時支、性別及指定年取得大運。只記本機，獨立於標籤與主體編號。"""

import json
from hashlib import sha256
from pathlib import Path

from ..data.common import stable_bytes, store
from .almanac import luck_pillar
from .native import CACHE


def luck_values(rows, *, save=False):
    keys = sorted(
        {(b.day, g, b.year) for b in rows if b.year and b.ts is None for g in b.genders}
    )
    if not keys:
        return {}
    digest = sha256(
        Path(__file__).with_name("almanac.py").read_bytes() + stable_bytes(keys)
    ).hexdigest()
    filename = CACHE / f"luck-{digest}.json"
    if filename.exists():
        data = json.loads(filename.read_bytes())
    else:
        data = [[luck_pillar(d, h, g, y) for h in range(12)] for d, g, y in keys]
        if save:
            store(filename, stable_bytes(data))
    return dict(zip(keys, data, strict=True))
