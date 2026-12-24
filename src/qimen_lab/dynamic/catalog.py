"""動態條件的方向在檢視任何分數前固定。主、首項及上升只是一一映射假說。"""

import json
from functools import lru_cache

from ..data.common import ROOT
from ..liuren import GENERALS
from ..liuyao import KIN, SPIRITS
from ..rules import Catalog, locked_catalog
from .plates import DAILY, DOORS, GODS, STARS, YI

DOMAINS = ("主勝", "首項結算為是", "事件時點", "市場上升")
TARGET = dict(zip(("football", "market", "quake", "fomc"), DOMAINS, strict=True))
SCHOOLS = {
    "Qimen": ["QG", "QP", "QR", "QH"],
    "Day": ["QD"],
    "Liuren": ["LK", "LL", "LT", "LG"],
    "Meihua": ["MH", "MS"],
    "Liuyao": ["LY", "LN"],
}
REL = ("比和", "主生客", "主克客", "客克主", "客生主")
SIGNS = (1, -1, 1, -1, 1)
NINE = ("賊克", "比用", "涉害", "遙克", "昴星", "別責", "八專", "伏吟", "反吟")
QREF = "《奇門遁甲統宗》時奇法、十干克應。轉盤見 dynamic/plates.py"
LREF = "《大六壬大全》四課三傳及天將，九宗門依鎖定 kinliuren"
MREF = "《梅花易數》年月日時起例、體用生剋及卦氣旺衰"
YREF = "《增刪卜易》八宮、世應、六親、六神。時間卦單爻變的比較假說"
PLATE_SIGNS = {
    "辛乙": -1,
    "乙辛": -1,
    "癸丁": -1,
    "丁癸": -1,
    "戊丙": 1,
    "丙戊": 1,
    "丙庚": 1,
    "庚丙": -1,
    "庚庚": -1,
    "乙乙": 1,
    "丙丙": -1,
    "丁丁": 1,
}
DOOR_SIGNS = (1, 1, -1, 0, 0, -1, -1, 1)
STAR_SIGNS = (-1, 1, 0, 1, 0, -1, -1, 1)
DEITY_SIGNS = (1, -1, 1, 1, -1, -1, 0, 0)
TIANJIANG = (1, -1, -1, 1, -1, 1, -1, -1, 1, -1, 1, 1)
PATH = ROOT / "configs/dynamic_rules.json"


def make():
    book = Catalog(DOMAINS)

    def add(f, k, text, sign=0, hazard=None):
        if f == "QD":
            ref = (
                "日家奇門",
                "三日一局",
                "《遁甲演義》日家奇門、kinqimen.gpan。日干按方位，支按後天卦",
            )
        elif f.startswith("Q"):
            ref = ("奇門遁甲", "時家轉盤與刻家", QREF)
        elif f.startswith("M"):
            ref = ("梅花易數", "時間與對照數字", MREF)
        elif f in ("LY", "LN"):
            ref = ("六爻納甲", "京房八宮", YREF)
        else:
            ref = ("大六壬", "中氣月將與節換對照", LREF)
        book.add(
            f, *ref, k, text, sign, sign, -sign if hazard is None else hazard, sign
        )

    for a in YI:
        for b in YI:
            add(
                "QG",
                a + b,
                f"天{a}加地{b}，主宮指示減客宮指示",
                PLATE_SIGNS.get(a + b, 0),
                0,
            )
    for items, signs, field in (
        (DOORS, DOOR_SIGNS, "門"),
        (STARS, STAR_SIGNS, "星"),
        (GODS, DEITY_SIGNS, "神"),
    ):
        for k, s in zip(items, signs, strict=True):
            add("QP", field + k, f"{field}{k}在主宮減在客宮", s, 0)
    for k, s in zip(REL, SIGNS, strict=True):
        add("QR", k, "主客宮五行" + k, s)
        add("LL", k, "干上神與支上神" + k, s)
        add("LN", k, "世應地支五行" + k, s)
        for label in ("本", "互", "變", "錯", "綜"):
            add(
                "MH",
                label + k,
                label + "卦依本卦動爻所在上下卦區分體用，體主用客" + k,
                s if label in ("本", "變") else 0,
            )
    for k in (
        "五不遇時",
        "白虎猖狂",
        "星伏吟",
        "星反吟",
        "門伏吟",
        "門反吟",
        "主宮死驚傷",
        "值符同宮白虎格",
    ):
        add("QH", k, k + "，白虎猖狂定義為辛加乙", -1 if k == "主宮死驚傷" else 0, 1)
    for k, s in zip(DOORS, DOOR_SIGNS, strict=True):
        add("QD", k + "門", k + "門臨日干方減臨日支方", s, 0)
    for k, s in zip(DAILY, (1, -1, -1, -1, 0, 1, -1, 1, 1), strict=True):
        add("QD", k, k + "星臨日干方減臨日支方", s, 0)
    for k in NINE:
        add("LK", k, "課體屬九宗門之" + k, 0, int(k in ("伏吟", "反吟", "涉害")))
    for k in ("元首", "重審"):
        add("LK", k, "賊克細分為" + k, 1 if k == "元首" else -1)
    for i in "一二三四":
        for k in ("下賊上", "上克下"):
            add("LL", i + k, "第" + i + "課" + k, 0, 1)
    for k, s in zip(GENERALS, TIANJIANG, strict=True):
        add("LG", k, f"天將{k}臨干上神減臨支上神", s, 0)
        for pos in "初中末":
            add("LT", pos + k, pos + "傳乘天將" + k, s)
    for k in ("初末沖", "三傳遞生", "三傳遞克", "初傳空亡", "初傳克干", "初傳生干"):
        add("LT", k, k, 1 if k in ("三傳遞生", "初傳生干") else -1)
    for k, s in zip("旺相休囚死", (1, 1, 0, -1, -1), strict=True):
        add("MS", k, "月令" + k + "，體卦減用卦", s)
    for i in range(1, 7):
        add("MS", str(i), f"動爻在第{i}爻")
    for k, s in zip(KIN, (-1, 1, 1, -1, 0), strict=True):
        add("LY", k, "世爻減應爻臨" + k, s)
        add("LY", "變" + k, "動爻變出" + k, s)
    for k, s in zip(SPIRITS, (1, -1, 0, -1, -1, -1), strict=True):
        add("LY", k, "世爻減應爻臨" + k, s)
    for k in ("動", "月破", "日沖", "旬空", "得令", "月生", "化回頭生", "化回頭克"):
        add(
            "LN",
            k,
            "世爻減應爻" + k,
            0 if k == "動" else 1 if k in ("得令", "月生", "化回頭生") else -1,
        )
    return book


@lru_cache(1)
def table():
    book = locked_catalog(PATH)
    if book.rules != make().rules:
        raise ValueError("動態判準已改動")
    return book


def encoded():
    b = make()
    return (
        json.dumps(
            dict(domains=DOMAINS, rules=[r.public() for r in b.rules]),
            indent=2,
            ensure_ascii=False,
        )
        + "\n"
    ).encode()
