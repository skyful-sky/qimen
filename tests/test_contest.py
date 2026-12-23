"""僅驗證計分的數學恆等式，不模擬人物或賽事結局。"""

from math import comb
from itertools import product
import pytest
from qimen_lab.contest import FULL, aggregate, chance, expected_trimmed


def test_different_k_and_enumeration():
    assert sum(FULL.values()) == 555
    assert chance([4, 5]) == pytest.approx(0.225)
    assert chance([5] * 29 + [4] * 526) == pytest.approx(137.3 / 555)
    for ks in [[], [1]]:
        with pytest.raises(ValueError):
            chance(ks)


def test_trimmed_identity_for_every_minimum_middle_maximum():
    for low, middle, high in product(range(6), repeat=3):
        if not low <= middle <= high:
            continue
        groups = {i: (middle, 5) for i in range(1, 9)}
        groups[1] = (low, 5)
        groups[8] = (high, 5)
        s = aggregate(2018, groups)
        assert s.raw == 6 * middle + low + high and s.denominator == 40
        assert s.trimmed == 6 * middle and s.trimmed_denominator == 30
        del groups[8]
        assert aggregate(2021, groups).trimmed is None
        assert aggregate(2017, groups).trimmed is None
    with pytest.raises(ValueError):
        aggregate(2021, {1: (6, 5)})


def test_expected_trimmed_by_exact_order_statistics():
    # 驗證對稱性，另以單組二項分布獨立檢查四選一。
    assert expected_trimmed([[2] * 5] * 8) == pytest.approx(15)
    cdf = [sum(comb(5, j) * (0.25**j) * (0.75 ** (5 - j)) for j in range(i)) for i in range(1, 6)]
    expected = 10 - sum(1 - c**8 + (1 - c) ** 8 for c in cdf)
    assert expected_trimmed([[4] * 5] * 8) == pytest.approx(expected)
    assert expected_trimmed([[4] * 5] * 7 + [[5] * 5]) < expected
    with pytest.raises(ValueError):
        expected_trimmed([[4] * 5] * 7)
