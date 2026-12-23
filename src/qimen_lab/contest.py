"""逐屆計分。命主、出題組及題目為不同層級。"""

from dataclasses import dataclass
from math import prod
from typing import Sequence

FULL = {
    2010: 9,
    2011: 15,
    2012: 15,
    2013: 16,
    **{y: 35 for y in range(2014, 2018)},
    **{y: 40 for y in range(2018, 2027)},
}


@dataclass(frozen=True)
class Score:
    raw: int
    denominator: int
    complete: bool
    trimmed: int | None
    trimmed_denominator: int | None


def aggregate(year: int, groups: dict[int, tuple[int, int]]) -> Score:
    """組內 (得分, 題數)。缺題不補零，不把 3+2 拆成兩個可刪單位。"""
    if year not in FULL or not groups:
        raise ValueError("未知屆次或沒有可評題")
    for k, (score, n) in groups.items():
        if (
            type(k) is not int
            or not 1 <= k <= 8
            or type(score) is not int
            or type(n) is not int
            or not 0 <= score <= n <= 5
            or not n
        ):
            raise ValueError("組別或分數有誤")
    raw = sum(s for s, n in groups.values())
    denominator = sum(n for s, n in groups.values())
    if denominator > FULL[year]:
        raise ValueError("分母超過該屆題數")
    complete = denominator == FULL[year]
    scores = sorted(s for s, n in groups.values())
    if year >= 2018 and complete:
        return Score(raw, denominator, True, sum(scores[1:-1]), 30)
    return Score(raw, denominator, complete, None, None)


def chance(ks: Sequence[int]) -> float:
    if not len(ks) or any(k < 2 or int(k) != k for k in ks):
        raise ValueError("無有效的選項數")
    return sum(1 / k for k in ks) / len(ks)


def expected_trimmed(group_sizes: Sequence[Sequence[int]]) -> float:
    """八組獨立亂猜，對各組 Poisson-binomial 分布精確積分，傳回 30 分制期望。"""
    if len(group_sizes) != 8 or any(len(ks) != 5 for ks in group_sizes):
        raise ValueError("須有八組各五題")
    tails = []
    for ks in group_sizes:
        chance(ks)
        pmf = [1.0]
        for k in ks:
            p = 1 / k
            pmf = [a * (1 - p) + b * p for a, b in zip(pmf + [0], [0] + pmf, strict=True)]
        tails.append([sum(pmf[t:]) for t in range(1, 6)])
    return sum(sum(x) - prod(x) - (1 - prod(1 - p for p in x)) for x in zip(*tails, strict=True))
