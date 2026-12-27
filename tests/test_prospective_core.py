"""僅從發現區讀入已發布報價，對照鎖定的研究實作。"""

import json

import numpy as np
import pandas as pd
import pytest

from qimen_lab.prospective.core import (
    PLAN,
    ROOT,
    consensus,
    instant,
    pinned,
    preflight,
    stamp,
)
from qimen_lab.research.models import baseline_predict


def test_all_frozen_t0_with_no_labels():
    preflight()
    for key, cols, n in [
        ("market", ["quote"], 7695),
        ("football", ["closing", "closing_draw"], 12724),
    ]:
        df = pd.read_parquet(ROOT / f"data/discovery/{key}.parquet", columns=cols)
        assert len(df) == n
        model = json.loads((ROOT / f"models/dynamic/{key}.json").read_bytes())[
            "baseline"
        ]
        p0 = baseline_predict(model, df)
        if key == "market":
            for source in ("polymarket", "metaculus"):
                assert np.array_equal([consensus(source, x) for x in df.quote], p0)
        else:
            for source in ("epl", "football"):
                rows = [
                    [p, d, 1 - p - d]
                    for p, d in zip(df.closing, df.closing_draw, strict=True)
                ]
                if source == "football":
                    rows = [[1 / v for v in row] for row in rows]
                q = [consensus(source, raw) for raw in rows]
                np.testing.assert_allclose(q, p0, rtol=0, atol=5e-16)


def test_unsupported_and_stale_inputs_fail_closed():
    with pytest.raises(ValueError, match="摘要"):
        pinned("configs/production_routes.json", PLAN["frozen_sha256"])
    for x in ("nan", "inf", None, False, 1, 0):
        with pytest.raises(ValueError):
            consensus("metaculus", x)
    for feed in ("football", "epl", "unavailable"):
        with pytest.raises(ValueError):
            consensus(feed, [])
    with pytest.raises(ValueError, match="時區"):
        instant("2026-12-27")
    assert stamp(instant("2026-12-27T10:38:00+08:00")) == "2026-12-27T02:38:00Z"
