"""逐盤比對並封裝無個人或標籤的日格。"""

from __future__ import annotations

import hashlib
import json

import numpy as np
import zstandard as zstd

from qimen_lab.data.common import ROOT, stable_bytes, store
from qimen_lab.expansion.fetch import YEARS
from qimen_lab.natal.domain_clock import WIDTH, annual_bank, signature
from qimen_lab.natal.domain_reference import reference
from qimen_lab.natal.domain_rules import FLOW, book, features
from qimen_lab.vault import ensure


def audit():
    lock = json.loads((ROOT / "configs/domain_clock.lock.json").read_bytes())
    ensure(lock["signature"] == signature(), "積分點版本不同")
    total = 0
    diffs = {
        k: 0
        for k in (
            "houses",
            "decade",
            "natal",
            "aids",
            "sha",
            "major",
            "body",
            "limit_hua",
            "annual_hua",
        )
    }
    samples = 0
    parts = []
    c = book()
    hit = np.zeros(len(c.rules), int)
    for y in YEARS:
        ds, x, digest = annual_bank(y)
        ensure(lock["hashes"][str(y)] == digest, "日格內容異動")
        parts.append(x.tobytes())
        z = x.reshape(-1, WIDTH)
        total += len(z)
        for key, (a, b) in zip(
            list(diffs)[:7],
            [(0, 12), (12, 24), (24, 28), (28, 40), (40, 52), (52, 64), (64, 65)],
            strict=True,
        ):
            diffs[key] += int((z[:, a:b] != z[:, a + 65 : b + 65]).any(axis=1).sum())
        # 固定的年齡格點用於算式差分，無人物或結果。
        age = 16 + np.arange(len(z)) % 68
        yy = y + age
        f = features(z, y, yy)
        hit += np.count_nonzero(f, axis=0)
        for family in ("TN", "TL", "TY", "FN", "FL", "FY"):
            ensure(np.all(f[:, c.mask(family)].sum(axis=1) == 4), "四化未守恆")
        for k, a, b in [("limit_hua", "TL", "FL"), ("annual_hua", "TY", "FY")]:
            diffs[k] += int(np.any(f[:, c.mask(a)] != f[:, c.mask(b)], axis=1).sum())
        clean = features(z, y, 0)
        ensure(not np.any(clean[:, c.mask(*FLOW)]), "缺觀察年時誤用歲運")
        for j in range(12):
            day = (y + 7 * j) % len(ds)
            sex = (j + y) % 2
            ix = day * 24 + sex * 12 + j
            for matrix, year in [(f, int(yy[ix])), (clean, 0)]:
                ref = reference(ds[day], j, sex + 1, year, z[ix])
                ensure(np.array_equal(matrix[ix], ref), "標量參照與矩陣不同")
                samples += 1
    payload = b"".join(parts)
    compressed = zstd.ZstdCompressor(level=16, write_checksum=True).compress(payload)
    ensure(
        zstd.ZstdDecompressor().decompress(compressed) == payload
        and len(compressed) < 10_000_000,
        "日格壓縮防線",
    )
    bank = ROOT / "data/features/domains/clock.zst"
    report = dict(
        charts=total,
        days=total // 24,
        width=WIDTH,
        scalar_verified=samples,
        rules=len(c.rules),
        families=c.count,
        triggered=int((hit > 0).sum()),
        discrepancies=diffs,
        bytes=len(compressed),
        bytes_raw=len(payload),
        sha256=hashlib.sha256(compressed).hexdigest(),
        table_sha256=hashlib.sha256(payload).hexdigest(),
    )
    config = (
        stable_bytes(dict(domains=c.domains, rules=[r.public() for r in c.rules]))
        + b"\n"
    )
    for p, b in [
        (bank, compressed),
        (ROOT / "configs/domain_rules.json", config),
        (
            ROOT / "reports/expansion/domain_clock.json",
            (json.dumps(report, indent=2, ensure_ascii=False) + "\n").encode(),
        ),
    ]:
        if p.exists():
            ensure(p.read_bytes() == b, "版本不一致")
        else:
            store(p, b)
    print(json.dumps(report, ensure_ascii=False))


if __name__ == "__main__":
    audit()
