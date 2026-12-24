"""最終擬合沿用時間邊界。不能把其後才結算的市場標籤帶進確認窗。"""

import numpy as np


def known_at_close(d):
    if "settled" not in d:
        return np.arange(len(d))
    latest = d.groupby("parent").settled.transform("max")
    if latest.isna().any() or d["parent"].isna().any() or (d.settled <= d.ts).any():
        raise ValueError("結算資訊不完整")
    usable = latest < d.ts.max()
    return np.flatnonzero(usable.to_numpy())
