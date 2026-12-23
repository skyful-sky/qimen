"""只由講義定稿的直接引文提取星宮條件。頻率不作結果、權重或效度證據。"""

import re
from collections import defaultdict

from ..references import confirmed

STAR = [
    "紫微",
    "天机",
    "太阳",
    "武曲",
    "天同",
    "廉贞",
    "天府",
    "太阴",
    "贪狼",
    "巨门",
    "天相",
    "天梁",
    "七杀",
    "破军",
    "左辅",
    "右弼",
    "文昌",
    "文曲",
    "天魁",
    "天钺",
    "禄存",
    "擎羊",
    "陀罗",
    "火星",
    "铃星",
    "地空",
    "地劫",
    "天马",
]
PALACE = [
    "命宫",
    "官禄宫",
    "事业宫",
    "财帛宫",
    "福德宫",
    "疾厄宫",
    "迁移宫",
    "夫妻宫",
    "田宅宫",
    "兄弟宫",
    "子女宫",
    "父母宫",
    "交友宫",
    "仆役宫",
]
LINK = r"(?:呢|星|这个|如果|他|它|是|就|要|又|来|一颗|这颗|刚好|到|的)*"
STARS = "(" + "|".join(STAR) + ")"
HOUSES = "(" + "|".join(PALACE) + "|命(?!主|理|也是|运|中))"
POS = re.compile(
    STARS
    + LINK
    + r"(?:入|在|落|坐|守|进|居|到|临)(?:在|于|这个|到|了|的|他|你|我|入)*"
    + HOUSES
)
REV = re.compile(
    HOUSES
    + LINK
    + r"(?:有|坐|是|见|坐守|就是|坐的|坐了|坐上|坐着|出现)(?:了|一颗|个|这个|是)*"
    + STARS
)
BAN = re.compile(
    r"阳宅|阴宅|风水|方位|家宅|命例|实例|案例|譬如|比方|例如|举例|病例|这个人|他是|她是|画中|放大图|图中|画面|板书|右侧|左侧|后期|看不清|不确定|主盘|先生的命|小姐的命|这张盘"
)
NEG = re.compile(
    r"没有|不在|不入|不坐|不是|不一定|不会|无|假设|不守|不见|不要|未见|没在|非|别看|可能|不能"
)


def extract(root):
    citations = defaultdict(set)
    n = 0
    quoted = 0
    for ref, t in confirmed(root):
        n += 1
        head = re.split(r"敲定|定档|复核|补看|校订|勘误|选项|采纳|候选", t, 1)[0]
        if BAN.search(head) or NEG.search(head):
            continue
        for quote in re.findall("「([^「」]{2,120})」", head):
            quoted += 1
            s = re.sub(r"[\s，,、。]", "", quote)
            pairs = POS.findall(s) + [(b, a) for a, b in REV.findall(s)]
            for star, pal in pairs:
                p = {"命": "命宫", "事业宫": "官禄宫", "交友宫": "仆役宫"}.get(pal, pal)
                citations[star, p].add(ref)
    if n != 26289:
        raise ValueError("確認條目數變更")
    rows = [
        {"star": k[0], "palace": k[1], "references": sorted(v), "count": len(v)}
        for k, v in sorted(citations.items(), key=lambda r: (-len(r[1]), r[0]))[:24]
    ]
    return {
        "confirmed": n,
        "quoted_segments": quoted,
        "distinct_pairs": len(citations),
        "conditions": rows,
    }
