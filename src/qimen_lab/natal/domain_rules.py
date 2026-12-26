"""全宮及旺弱乘積。欄位次序與條件真值在同一處定義。禁止從個案結果修訂符號。"""

from __future__ import annotations

import json
from functools import cache
from itertools import product

import numpy as np

from ..calendar import GAN, ZHI
from ..data.common import ROOT
from ..rules import Catalog
from .bazi import HIDDEN
from .domain_clock import HOUSES, TAGS

TARGETS = json.loads((ROOT / "configs/domain_polarities.json").read_bytes())["targets"]
GODS = "財官印食傷比"
STRENGTH = ("弱", "強")
MEET = ("見", "日合", "日沖", "月合", "月沖")
SCHOOLS = {
    "Strength": ("BU", "BA", "BY", "BL", "BC"),
    "Tianji": ("TP", "TN", "TL", "TY"),
    "Feixing": ("FP", "FN", "FL", "FY", "FS"),
}
FLOW = ("BL", "BY", "BC", "TL", "TY", "FL", "FY")
BASIC = np.array([GAN.index(HIDDEN[z][0]) for z in ZHI])
BZ = "lunar-python 藏干主氣與十神、子平扶抑代理，見 domains_protocol.json"
TJ = "Renhuai123/ziwei-doushu lib/ziwei/algorithm.ts、patterns-dingza.ts，生年四化定星、移宮代理"
FX = "x-iztro 本命盤與 natal.ziwei_features.SIHUA 十干表，限宮干、歲干各自飛入本命宮"
BRANCHES = tuple(h + j for h in ("日", "月") for j in ("合", "沖"))


def domain(task):
    return task.split("_", 1)[1] if task.startswith(("when_", "which_")) else task


def signed_god(strong, god):
    return 1 if (god in "財官食傷") == bool(strong) else -1


@cache
def book():
    c = Catalog(tuple(TARGETS))
    for prefix, school, source in (("T", "天紀", TJ), ("F", "飛星", FX)):
        frames = [
            ("P", "本宮", "吉煞身空"),
            ("N", "生年", TAGS),
            ("L", "大限", TAGS),
            ("Y", "流年", TAGS),
        ]
        if prefix == "F":
            frames.append(("S", "自化", TAGS))
        for family, kind, tags in frames:
            for h, tag in product(HOUSES, tags):
                sign = 1 if tag in "吉祿權科" else -1 if tag in "煞忌" else 0
                desc = {
                    "吉": "見六吉任一",
                    "煞": "見六煞任一",
                    "身": "身宮所在",
                    "空": "無十四主星",
                }.get(tag, "化" + tag + "落入")
                pol = [
                    p * sign if h in houses else 0
                    for p, houses, _, _ in TARGETS.values()
                ]
                c.add(
                    prefix + family,
                    "紫微斗數",
                    school,
                    source,
                    h + tag,
                    kind + desc + "·" + h,
                    *pol,
                )

    def add(group, key, text, seed=None, anchor=None):
        # 喜忌及沖合正負已在逐盤謂詞中相乘，此處只決定事件方向。
        signs = [
            p
            if (seed is None or seed in gods) and (not anchor or place == anchor)
            else 0
            for p, _, gods, place in TARGETS.values()
        ]
        c.add(group, "四柱", "子平扶抑", BZ, key, text, *signs)

    for g in GODS:
        add("BU", g, "三柱年、月透干或三支主氣見" + g, "無")
    for strong, label in enumerate(STRENGTH):
        add("BA", label, "強度所屬為" + label, "無")
        for g in GODS:
            sign = signed_god(strong, g)
            add(
                "BA",
                label + g,
                f"身{label}且原局見{g}，取{'喜正' if sign == 1 else '忌負'}",
                g,
            )
    for family, label in (("BY", "流年"), ("BL", "大運")):
        for g in GODS:
            add(family, "干" + g, label + "干屬" + g, "無")
        for strength, g, action in product(STRENGTH, GODS, MEET):
            hit = (
                "直接顯露"
                if action == "見"
                else f"支與{action[0]}支{'六合' if action[1] == '合' else '六沖'}"
            )
            add(
                family,
                strength + g + action,
                f"身{strength}乘{label}干{g}喜忌，{hit}。喜取正、忌取負，沖再反號",
                g,
                None if action == "見" else action[0],
            )
    for turn, engage in product(("歲", "運"), BRANCHES):
        add("BC", turn + engage, turn + "支對" + engage[0] + "支，合正沖負", "無")
    for h, a, b in product("日月", "合沖", "合沖"):
        add(
            "BC",
            h + a + b,
            "大運" + a + "且流年" + b + h + "支，雙合正、雙沖負，異向按流年",
            "無",
        )
    return c


def god_code(master, stems):
    """與日干比。相生同陰陽為食神、異為傷官；官殺、印梟、正偏財各自歸組。"""
    step = (stems // 2 - master // 2) % 5
    return np.where(
        step == 1, 3 + ((stems - master) % 2), np.take([5, 3, 0, 1, 2], step)
    )


def features(chart, by, year):
    """各列為單一積分點。year=0 明確表示無觀察年。"""
    c = book()
    a = np.asarray(chart, dtype=np.int16)
    n = len(a)
    by = np.broadcast_to(np.asarray(by, np.int16), (n,))
    year = np.broadcast_to(np.asarray(year, np.int16), (n,))
    dated = year > 0
    age = year - by + 1 + a[:, 187]
    pos = np.arange(n)
    chunks = []
    for start in (0, 65):
        s = a[:, start : start + 65]
        branches = s[:, :12]
        ranges = s[:, 12:24]
        dec = (age[:, None] >= ranges) & (age[:, None] < ranges + 10)
        if np.any(dec.sum(axis=1) > 1):
            raise ValueError("重疊的大限")
        valid = dated & dec.any(axis=1)
        limit = dec.argmax(axis=1)
        natal = s[:, 24:28]
        flow = (year - 4) % 12
        chunks.append(
            np.stack(
                (s[:, 28:40], s[:, 40:52], branches == s[:, 64, None], 1 - s[:, 52:64]),
                axis=-1,
            )
        )

        def located(b, t):
            return b[:, :, None] == t[:, None, :]

        chunks.append(located(branches, natal))
        if not start:
            # 天紀四化不移，將十二宮各以大限宮、歲支為新命宮起點。
            chunks.append(
                located((limit[:, None] - np.arange(12)) % 12, natal)
                & valid[:, None, None]
            )
            chunks.append(
                located((flow[:, None] - np.arange(12)) % 12, natal)
                & dated[:, None, None]
            )
        else:
            trans = a[:, 142:182].reshape(n, 10, 4)
            stems = a[:, 130:142]
            dx = trans[pos, stems[pos, limit]]
            chunks.append(located(branches, dx) & valid[:, None, None])
            chunks.append(
                located(branches, trans[pos, (year - 4) % 10]) & dated[:, None, None]
            )
            dest = trans[pos[:, None], stems[pos[:, None], branches]]
            chunks.append(branches[:, :, None] == dest)
    y, m, d, offset, direction, prior = a[:, 182:].T
    master = (d % 10)[:, None]
    hidden = BASIC[np.column_stack([y, m, d]) % 12]
    gods = god_code(master, np.column_stack([y % 10, m % 10, hidden]))
    # 月支主氣權重三，其他主氣及天干各一，共七。
    strong = (np.isin(gods, [2, 5]) @ np.array([1, 1, 1, 3, 1])) >= 4
    groups = np.arange(6)
    match = (gods[:, :, None] == groups).any(axis=1)
    chunks.append(match)
    sign = np.array([[signed_god(i, g) for g in GODS] for i in range(2)])
    chunks.append(
        np.stack(
            [
                np.column_stack((strong == i, match * sign[i] * (strong == i)[:, None]))
                for i in range(2)
            ],
            axis=1,
        )
    )
    step = (year - by - offset) // 10 + 1
    relation = []
    for pillar, available in (
        ((year - 4) % 60, dated),
        ((m + direction * step) % 60, dated & (step >= 1) & (step <= 12)),
    ):
        member = (god_code(master, pillar[:, None] % 10) == groups) & available[:, None]
        chunks.append(member)
        meet = []
        for host in (d % 12, m % 12):
            b = pillar % 12
            meet.extend(
                [((b + host) % 12 == 1) & available, (abs(b - host) == 6) & available]
            )
        actions = np.column_stack([available, *meet]).astype(np.int8)
        actions[:, [2, 4]] *= -1
        aligned = (
            member[:, None, :]
            * sign[None, :, :]
            * (strong[:, None, None] == np.arange(2)[None, :, None])
        )
        chunks.append(aligned[:, :, :, None] * actions[:, None, None, :])
        relation.append(actions[:, 1:])
    chunks.extend(relation)
    for i in (0, 2):
        both = abs(relation[1][:, i : i + 2, None]) * relation[0][:, None, i : i + 2]
        chunks.append(both)
    x = np.column_stack([z.reshape(n, -1) for z in chunks]).astype(np.int8)
    if x.shape != (n, len(c.rules)) or x.max() > 1 or x.min() < -1:
        raise ValueError("全宮或旺弱欄位異常")
    return x
