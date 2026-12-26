"""開放事件機率到多選一機率。詞彙層與推論層之間僅傳無識別的 Atom。"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable, Sequence

from .option_filter import minimize
from .semantics import Atom, bind_stem, parse_option, surface_scores


@dataclass(frozen=True)
class Question:
    statements: tuple[tuple[Atom, ...], ...]
    surface: tuple[float, ...]
    blocked: bool = False


@dataclass(frozen=True)
class Projection:
    probabilities: tuple[float, ...]
    supported: bool
    reason: str


def prepare(options: Sequence[str], stem: str | None = None) -> Question:
    """題幹與選項先全部通過同一白名單，再解析。任一側觸及禁詞則整題均勻。"""
    if not 2 <= len(options) <= 12 or isinstance(options, (str, bytes, dict)):
        raise ValueError("須提供逐一分隔的選項")
    try:
        context = minimize(stem) if stem is not None else ""
        tokens = tuple(minimize(v) for v in options)
        parsed = tuple(parse_option(v) for v in tokens)
        return Question(bind_stem(context, tokens, parsed), surface_scores(tokens))
    except ValueError:
        return Question(tuple(() for _ in options), tuple(0.0 for _ in options), True)


def softmax(scores):
    m = max(scores)
    vals = [math.exp(v - m) for v in scores]
    total = math.fsum(vals)
    return tuple(v / total for v in vals)


# 事件的去重鍵、普通機率、待評估機率。鍵可合併同義詞投影。
Estimator = Callable[[Atom], tuple[str, float, float] | None]


def project(question: Question, estimate: Estimator, *, surface=True) -> Projection:
    base = question.surface if surface else (0.0,) * len(question.surface)

    def abstain(reason):
        return Projection(softmax(base), False, reason)

    if question.blocked:
        return abstain("隔離")
    scores = []
    for events, prior in zip(question.statements, base, strict=True):
        if not events:
            return abstain("未知語意")
        seen = {}
        terms = [prior]
        for atom in events:
            mapping = estimate(atom)
            if mapping is None:
                return abstain("無可轉移模型")
            key, p0, p = mapping
            if not all(0 < v < 1 for v in (p0, p)):
                raise ValueError("原子事件機率必須有界且有限")
            if key in seen:
                if seen[key] != atom.polarity:
                    return abstain("條件互斥")
                continue
            seen[key] = atom.polarity
            terms.append(
                math.log(p) - math.log(p0)
                if atom.polarity == 1
                else math.log1p(-p) - math.log1p(-p0)
            )
        scores.append(math.fsum(terms))
    return Projection(softmax(scores), True, "全部選項可投影")
