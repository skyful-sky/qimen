"""京房八宮納甲。只接受已知卦及動爻，不用隨機數造卦。"""

from qimen_lab.calendar import GAN, ZHI
from qimen_lab.meihua import BITS, GUA, BRANCH_ELEMENT, GUA_ELEMENT, relative, split

# 本宮、一至五世、遊魂、歸魂
MASKS = (0, 1, 3, 7, 15, 31, 23, 16)
PALACE = {
    9 * b ^ mask: (gua, i) for b, gua in zip(BITS, GUA, strict=True) for i, mask in enumerate(MASKS)
}
NAJIA = dict(
    zip(
        GUA,
        ("甲壬子", "丁丁巳", "己己卯", "庚庚子", "辛辛丑", "戊戊寅", "丙丙辰", "乙癸未"),
        strict=True,
    )
)
SPIRITS = ("青龍", "朱雀", "勾陳", "螣蛇", "白虎", "玄武")
KIN = ("兄弟", "子孫", "妻財", "官鬼", "父母")


def stems(value: int) -> tuple[str, ...]:
    upper, lower = split(value)
    pairs = []
    for i in range(6):
        gua = lower if i < 3 else upper
        recipe = NAJIA[gua]
        step = 2 if gua in "乾震坎艮" else -2
        pairs.append(recipe[int(i >= 3)] + ZHI[(ZHI.index(recipe[2]) + step * i) % 12])
    return tuple(pairs)


def chart(value: int, day_stem: str, moving=()) -> dict:
    split(value)
    if len(day_stem) != 1 or day_stem not in GAN:
        raise ValueError("須給定日干")
    anchor = (0, 0, 1, 1, 2, 3, 4, 4, 5, 5)[GAN.index(day_stem)]
    gua, i = PALACE[value]
    subject = (6, 1, 2, 3, 4, 5, 4, 3)[i]
    changes = tuple(moving)
    if any(type(n) is not int or not 1 <= n <= 6 for n in changes) or len(set(changes)) != len(changes):
        raise ValueError("動爻須為相異的一至六")
    changed = value ^ sum(1 << (n - 1) for n in changes)

    def kin(pair):
        return KIN[relative(GUA_ELEMENT[gua], BRANCH_ELEMENT[pair[1]])]

    lines = []
    for j, (pair, other) in enumerate(zip(stems(value), stems(changed), strict=True)):
        lines.append(
            {
                "line": j + 1,
                "stem_branch": pair,
                "kin": kin(pair),
                "spirit": SPIRITS[(anchor + j) % 6],
                "moving": j + 1 in changes,
                "to": other,
                "to_kin": kin(other),
            }
        )
    return {
        "palace": gua,
        "generation": ("本宮", "一世", "二世", "三世", "四世", "五世", "遊魂", "歸魂")[i],
        "subject": subject,
        "object": (subject + 2) % 6 + 1,
        "changed": changed,
        "lines": lines,
    }
