"""使用真實抽樣日格與小型排盤邊界測試，無人生結果。"""

from datetime import datetime

import numpy as np
import pytest

from qimen_lab.calendar import pillars
from qimen_lab.data.splits import ROOT
from qimen_lab.expansion.fetch import days
from qimen_lab.natal import domain_clock as engine
from qimen_lab.natal.almanac import CYCLE, luck_pillar
from qimen_lab.natal.moments import asdate, daykey


def test_three_pillar_bands_and_palaces():
    d = daykey(days(1975)[0])
    locked = ROOT / "data/raw/ziwei-doushu/lib/ziwei/algorithm.ts"
    if not locked.exists():
        pytest.skip("本機沒有上游引擎，另驗證鎖定的整體摘要")
    a = engine.build([d])[0]
    assert a.shape == (2, 12, engine.WIDTH)
    np.testing.assert_array_equal(a[..., :28], a[..., 65:93])
    for gender in (1, 2):
        for h in (0, 1, 5, 11):
            u = a[gender - 1, h]
            y, m, n, age, sign, prior = map(int, u[-6:])
            t = asdate(d)
            assert (
                tuple(CYCLE[i] for i in (y, m, n))
                == pillars(datetime(t.year, t.month, t.day, h * 2))[:3]
            )
            for year in (
                t.year + age,
                t.year + age + 9,
                t.year + age + 10,
                t.year + 60,
            ):
                index = (year - t.year - age) // 10 + 1
                assert CYCLE[(m + sign * index) % 60] == luck_pillar(d, h, gender, year)
            assert sum(u[28:40]) <= 6 and sum(u[40:52]) <= 6
            assert prior in (0, 1)
