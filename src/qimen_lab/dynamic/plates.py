"""獨立整數轉盤。以 bazaar-of-fates、kinqimen 的鎖定版本作差分。"""

from datetime import datetime, time, timedelta
from functools import lru_cache
from typing import NamedTuple

from ..calendar import GAN, ZHI
from .clocks import Moment, term_at

RING = (1, 8, 3, 4, 9, 2, 7, 6)
PALACE = " 坎坤震巽中乾兌艮離"
PHASE = " 水土木木土金金土火"
STARS = "蓬任沖輔英芮柱心"
DOORS = "休生傷杜景死驚開"
GODS = ("值符", "騰蛇", "太陰", "六合", "白虎", "玄武", "九地", "九天")
YI = "戊己庚辛壬癸丁丙乙"
JU = (
    "174",
    "285",
    "396",
    "852",
    "963",
    "174",
    "396",
    "417",
    "528",
    "417",
    "528",
    "639",
    "936",
    "825",
    "714",
    "258",
    "147",
    "936",
    "714",
    "693",
    "582",
    "693",
    "582",
    "471",
)
DAILY = ("太乙", "攝提", "軒轅", "招搖", "天符", "青龍", "咸池", "太陰", "天乙")


def zhirun(t: Moment):
    """符頭後九日為交節上限，重遇時只允許芒種、大雪置閏。"""
    block = t.local.date() + timedelta(days=int(t.local.hour == 23) + 9 - t.day % 15)
    cut = datetime.combine(block, time()) + (t.reference - t.local)
    k = term_at(cut)[1]
    previous = term_at(cut - timedelta(days=15))[1]
    return (k + int(k == previous and k not in (11, 23))) % 24


def layout(t: Moment, method="chaibu"):
    k = zhirun(t) if method == "zhirun" else t.term
    sign = 1 if k < 12 else -1
    yuan = t.day % 15 // 5
    if method == "maoshan":
        yuan = min(int(t.elapsed // (120 * 3600)), 2)
    elif method == "yin":
        year, m, d = t.lunar
        num = ZHI.index(year) + 1 + m + d + t.hour % 12 + 1
        return sign, (num - 1) % 9 + 1, t.day, t.hour
    elif method == "minute":
        half = t.hour % 12 < 6
        return (
            1 if half else -1,
            int(JU[0 if half else 12][t.hour % 15 // 5]),
            t.hour,
            t.minute,
        )
    elif method not in ("chaibu", "zhirun"):
        raise ValueError("時家或刻家排局法無效")
    return sign, int(JU[k][yuan]), t.day, t.hour


def instrument(index):
    return YI[index // 10] if index % 10 == 0 else GAN[index % 10]


def edge(p):
    return RING.index(2 if p == 5 else p)


class Plate(NamedTuple):
    sign: int
    ju: int
    earth: tuple
    sky: tuple
    star: tuple
    door: tuple
    god: tuple
    star_rot: int
    gate_rot: int
    chief: int

    def position(self, index):
        """中五的寄干與坤二同轉，保留本干與寄干的區別。"""
        return (edge(self.earth.index(instrument(index))) + self.star_rot) % 8


@lru_cache(maxsize=1080)
def rotate(sign, ju, idx):
    if sign not in (-1, 1) or not 1 <= ju <= 9 or not 0 <= idx < 60:
        raise ValueError("轉盤輸入無效")
    earth = [""] * 10
    for j, stem in enumerate(YI):
        earth[(ju - 1 + sign * j) % 9 + 1] = stem
    fu = earth.index(YI[idx // 10])
    goal = edge(earth.index(instrument(idx)))
    shi = edge((fu - 1 + sign * (idx % 10)) % 9 + 1)
    star = (goal - edge(fu)) % 8
    gate = (shi - edge(fu)) % 8
    return Plate(
        sign,
        ju,
        tuple(earth),
        tuple(earth[RING[(i - star) % 8]] for i in range(8)),
        tuple(STARS[(i - star) % 8] for i in range(8)),
        tuple(DOORS[(i - gate) % 8] for i in range(8)),
        tuple(GODS[(i - goal) * sign % 8] for i in range(8)),
        star,
        gate,
        fu,
    )


@lru_cache(maxsize=120)
def daily(yang, day):
    """《遁甲演義》三日移休，日星與陰遁方向採 kinqimen.gpan。"""
    if not 0 <= day < 60:
        raise ValueError("日序無效")
    sign = 1 if yang else -1
    start = 8 if yang else 2
    stars = tuple(DAILY[((p - start) * sign - day) % 9] for p in range(1, 10))
    order = (1, 2, 3, 4, 6, 7, 8, 9)
    rest = order[(day // 3 if yang else -1 - day // 3) % 8]
    doors = tuple(DOORS[(i - edge(rest)) * sign % 8] for i in range(8))
    return stars, doors
