"""命理條件名錄。方向為可否證的代理假設，並非原書聲稱的現代事件機率。"""

import json
import re
from functools import lru_cache
from itertools import product

from opencc import OpenCC

from ..calendar import GAN, ZHI
from ..data.common import ROOT
from ..rules import Catalog
from ..sources import check_engine
from .native import bridge
from .sources import extra

HEALTH = "本人死亡風險"
ART = "創作表演職業"
GODS = ("比肩", "劫财", "食神", "伤官", "偏财", "正财", "七杀", "正官", "偏印", "正印")
REL = ("干合", "支合", "支沖", "支穿", "支刑", "入墓", "主克賓")
PAIRS = ("年日", "年時", "月日", "月時")
LIFE = ("命宮", "官祿", "財帛", "疾厄")
SANHE = "紫微 天機 太陽 武曲 天同 廉貞 天府 太陰 貪狼 巨門 天相 天梁 七殺 破軍 左輔 右弼 文昌 文曲 天魁 天鉞 擎羊 陀羅 火星 鈴星 地空 地劫".split()
QIMEN = ("開門", "休門", "生門", "景門", "死門", "驚門", "傷門", "杜門", "天芮", "白虎")
SCHOOLS = {
    "Ziping": ["ZP"],
    "Qiongtong": ["QT"],
    "Mangpai": ["MP", "DY"],
    "Tianji": ["TJ", "NT"],
    "Sanhe": ["SH"],
    "Feixing": ["FX"],
    "Qimen": ["QM"],
}
FAMILIES = ("ZP", "QT", "MP", "DY", "SS", "YS", "TJ", "NT", "SH", "FX", "QM")
DYNAMIC = "火贪格 铃贪格 化禄入命 化忌入命 化忌入迁 禄存守命 禄存守身 天马入命 天马在迁 化科入命 化科入身 昌曲坐命 昌曲同会".split()
TRAD = OpenCC("s2t").convert


@lru_cache
def climate():
    base = extra(ROOT)
    quick = json.loads((base.parent / "classics/data/bazi-qiongtong.json").read_bytes())
    detail = json.loads((base / "climate-details.json").read_bytes())
    groups = json.loads((base / "climate-rules.json").read_bytes())
    full = [r for r in groups if r["id"] in detail]
    if (
        len(full) != 362
        or len({r["id"] for r in full}) != 362
        or sum(map(len, quick.values())) != 120
    ):
        raise ValueError("調候版本不一致")
    return quick, full


def pattern_records():
    p = check_engine(ROOT, "ziwei-doushu") / "lib/ziwei"
    data = (p / "patterns.ts").read_text()
    entries = {
        n: [("patterns.ts", "native")]
        for n in re.findall(r"\bname:\s*'([^']+)'", data) + DYNAMIC
    }
    for group in ("dinggui", "dingfu", "dingpin"):
        name = "patterns-" + group + ".ts"
        for n, flag in re.findall(
            r"\bname:\s*'([^']+)',[\s\S]*?status:\s*'([^']+)'", (p / name).read_text()
        ):
            entries.setdefault(n, []).append((name, flag))
    return entries


@lru_cache
def catalog():
    c = Catalog([HEALTH, ART])

    def add(group, school, source, key, desc, h=0, a=0):
        system = (
            "紫微斗數"
            if group in {"TJ", "NT", "SH", "FX"}
            else "奇門終身"
            if group == "QM"
            else "八字"
        )
        c.add(group, system, school, source, key, desc, h, a)

    for layer, god in product(("透干", "藏干", "月令"), GODS):
        add(
            "ZP",
            "子平",
            "子平真詮·論用神、論用神成敗救應。藏干及十神取 lunar-python",
            layer + god,
            layer + "見" + TRAD(god),
            {"七杀": 1, "劫财": 1, "正印": -1, "食神": -1}.get(god, 0),
            {"食神": 1, "伤官": 1, "偏印": 1, "正官": -1}.get(god, 0),
        )
    for n, h in zip(
        ("月令生扶", "日主通根", "比印過半", "食傷洩秀"), (-1, -1, 0, 0), strict=True
    ):
        add(
            "ZP",
            "子平",
            "子平真詮·論十干得時不旺失時不弱，操作定義見 bazi.py",
            n,
            n,
            h,
            int(n == "食傷洩秀"),
        )
    for gan, zhi in product(GAN, ZHI):
        add(
            "QT",
            "窮通寶鑑",
            "Mingyu climate-rules∩climate-details 及 bazi-qiongtong",
            gan + zhi,
            gan + "日" + zhi + "月。取優先條件首用，透於年月時為正，缺為負",
            -1,
            0,
        )
    for pair, rule in product(PAIRS + ("運日", "歲日"), REL):
        add(
            "MP" if pair in PAIRS else "DY",
            "盲派賓主",
            "賓主做功之操作定義見 bazi.relations。年月、運歲為賓，日時為主",
            pair + rule,
            pair + "之" + rule,
            (-1, -1, 1, 1, 1, 1, 0)[REL.index(rule)],
            int(rule == "主克賓"),
        )
    for g, k in [("SS", "names"), ("YS", "annual")]:
        for name in star_names()[k]:
            danger = (
                1
                if re.search(
                    "刃|灾|病|丧|吊|虎|网|煞|厄|破|披麻|六厄|流霞|亡神|四废", name
                )
                else -1
                if re.search("德|贵|福|天医|天赦", name)
                else 0
            )
            add(
                g,
                "神煞",
                "Mingyu " + ("shensha.ts" if g == "SS" else "fortune-shensha.ts"),
                name,
                ("本命" if g == "SS" else "觀察年") + TRAD(name),
                danger,
                int(
                    bool(
                        re.search("文昌|桃花|华盖|学堂|词馆|红艳|德秀|十灵|六秀", name)
                    )
                ),
            )
    for name, files in sorted(pattern_records().items()):
        if all(flag == "unreachable" for _, flag in files):
            continue
        adverse = any("dingpin" in p for p, _ in files) or bool(
            re.search("忌|夹命$|廉杀|巨火|铃昌陀", name)
            and re.search("羊|陀|火|铃|空|劫|忌", name)
        )
        add(
            "TJ",
            "天紀",
            "Renhuai123 " + ", ".join(p + " [" + flag + "]" for p, flag in files),
            name,
            TRAD(name),
            1 if adverse else -1 if re.search("天梁|同梁|紫府|禄|魁钺", name) else 0,
            int(bool(re.search("昌|曲|文|机月|科|贪", name))),
        )
    notes = json.loads((ROOT / "configs/tianji_conditions.json").read_bytes())
    for i, r in enumerate(notes["conditions"]):
        name, pal = r["star"], r["palace"]
        h = (
            1
            if name in {"擎羊", "火星", "铃星", "地空", "地劫", "陀罗"}
            else -1
            if name in {"天梁", "天同", "紫微", "天府"}
            else 0
        )
        add(
            "NT",
            "天紀",
            "確定講義 tianji_conditions.json#conditions/"
            + str(i)
            + " "
            + r["references"][0],
            str(i),
            TRAD(name + "入" + pal),
            h if pal in {"命宫", "疾厄宫"} else 0,
            int(
                name in {"天机", "文昌", "文曲", "贪狼", "太阴"}
                and pal in {"命宫", "官禄宫", "福德宫"}
            ),
        )
    for n in SANHE:
        add(
            "SH",
            "通行三合",
            "x-iztro，命財官遷三方四正",
            n,
            "會照" + n,
            1
            if n in SANHE[-6:]
            else -1
            if n in {"紫微", "天府", "天同", "天梁"}
            else 0,
            int(n in {"文昌", "文曲", "貪狼", "天機", "太陰", "廉貞"}),
        )
    for n in ("命宮", "官祿"):
        add("SH", "通行三合", "x-iztro 身宮", n, "身在" + n)
    for p in LIFE:
        for n in "祿權科忌":
            add(
                "FX",
                "飛星",
                "x-iztro 宮干，十干四化表見 ziwei_features.py",
                p + n,
                p + "自化" + n,
                (1 if n == "忌" else -1 if n == "祿" else 0)
                if p in ("命宮", "疾厄")
                else 0,
                int(n == "科" and p in ("命宮", "官祿")),
            )
        add(
            "FX",
            "飛星",
            "宮干引化至對宮",
            p + "沖",
            p + "化忌入對宮",
            int(p in ("命宮", "疾厄")),
            0,
        )
        if p != "命宮":
            add("FX", "飛星", "宮干引化至命宮", p + "入", p + "化忌入命", 1, 0)
    for source, house, n in product(("限", "歲"), ("命宮", "疾厄"), ("祿", "忌")):
        add(
            "FX",
            "飛星",
            "x-iztro 虛歲大限宮干或觀察年天干",
            source + house + n,
            source + "化" + n + "入" + house,
            1 if n == "忌" else -1,
            0,
        )
    add("FX", "飛星", "十干四化，同一顆星化忌", "雙忌", "大限與觀察年雙忌疊星", 1, 0)
    for n in QIMEN:
        add(
            "QM",
            "終身局",
            "bazaar-of-fates 時家拆補，晚子依原局換日，日干在天盤，甲遁旬儀",
            n,
            "日干宮遇" + n,
            (-1, -1, -1, 0, 1, 1, 1, 0, 1, 1)[QIMEN.index(n)],
            int(n == "景門"),
        )
    if not 300 <= len(c.rules) <= 500:
        raise ValueError("命理規則數量不在設計範圍")
    return c


@lru_cache
def star_names():
    # 原生程式需有效輸入才能回傳內建名稱。只取 G1 已公開的曆日，不保留其屬性。
    from ..data.splits import load
    from .almanac import mingyu_keys
    from .moments import births

    row = next(births(load("wikidata")))
    t = bridge("mingyu", [next(mingyu_keys(row))])
    return {k: t[k] for k in ("names", "annual")}
