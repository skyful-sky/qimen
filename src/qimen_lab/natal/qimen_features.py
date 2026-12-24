"""出生局只在實際時刻已知時啟用，以天盤日干取宮，中五寄坤二。"""

from ..data.common import ROOT
from ..qimen import natal_chart
from .catalog import QIMEN


def day_palace(q):
    stem = q["day_gz"][0]
    if stem == "甲":
        stem = q["xun_yi"]
    (p,) = [p for p in q["palaces"] if p["sky_stem"] == stem]
    if p["palace"] == 5:
        p = next(p for p in q["palaces"] if p["palace"] == 2)
    return p


def facts(clock):
    if clock is None:
        return {}
    q = natal_chart(clock, ROOT)["chart"]
    p = day_palace(q)
    return {("QM", s): 1 for s in (p["gate"], p["star"][:2], p["god"]) if s in QIMEN}
