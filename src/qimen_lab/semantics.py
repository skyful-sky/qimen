"""不依賴資料集、網路、行事曆、命盤或模型的封閉詞彙語意層。"""

from __future__ import annotations
from dataclasses import dataclass
import math
import re
import unicodedata


@dataclass(frozen=True)
class Atom:
    domain: str
    year_window: tuple[int, int] | None = None
    polarity: int = 1
    magnitude: float | None = None
    age_window: tuple[int, int] | None = None

    def __post_init__(self):
        if self.polarity not in (-1, 1):
            raise ValueError("極性無效")
        for interval in (self.year_window, self.age_window):
            if interval is not None and interval[0] > interval[1]:
                raise ValueError("事件窗倒置")


# 由長詞優先匹配，親屬、職業與疾病不可互作結果。
LEXICON = {
    "relative_death": r"父親過世|母親過世|父亡|母亡|父喪|母喪|喪父|喪母|喪偶|配偶身故|家人去世|親人離世",
    "death_u60": r"(?:六十|60)歲前(?:死亡|去世|身故)|早於60歲身故",
    "death": r"死亡|身故|辭世|去世|過世|逝世|離世|病逝|自殺|亡故|往生|壽終",
    "divorce": r"離婚|離異|婚姻破裂|解除婚約|分居|離婚訴訟",
    "marriage": r"初婚|再婚|結婚|婚嫁|成婚|嫁娶|登記婚姻|婚禮|結為夫妻|已婚|未婚|婚配",
    "birth_child": r"誕下|生子|生女|生兒|添丁|生育|子女|孩子|兒子|女兒|懷孕|流產|生產",
    "sibling": r"兄弟姐妹|兄弟姊妹|手足|兄弟|姐妹|姊妹|獨生",
    "health": r"患病|重病|健康問題|生病|癌症|腫瘤|病患|罹患|入院|住院|疾病|中風|病危",
    "surgery": r"手術|開刀|動刀",
    "injury": r"車禍|交通意外|受傷|骨折|遇溺|意外事故|傷災|身體受損|工傷|血光之災",
    "education": r"小學|大專|中學|高中|本科|學士|碩士|博士|大學|學歷|畢業|入學|留學|進修|升學|輟學|退學",
    "migration": r"移民|遷居|搬家|搬遷|出國|移居|旅居|定居海外|離鄉|移徙",
    "property": r"置業|購房|買房|買樓|購置物業|賣樓|出售物業|房產",
    "promotion": r"升職|晉升|升遷|升官|加薪|獲提拔",
    "job_loss": r"失業|被裁員|解僱|被辭退|被開除|停職",
    "job_change": r"轉工|轉職|跳槽|換工作|轉行|離職|辭職|退休|工作變動",
    "business": r"創業|經商|開公司|做生意|營商|商人|企業家|生意人|老闆|自僱|自行開業",
    "loss": r"破財|虧損|投資失利|負債|破產|欠債|經濟困難|損失|財務危機",
    "profit": r"獲利|盈利|致富|發財|收入增加|賺錢|中獎|橫財|獲得遺產",
    "legal": r"訴訟|官司|入獄|監禁|被捕|刑事|坐牢|檢控|牢獄",
    "creative": r"藝術家|畫家|畫師|演員|演藝|音樂家|音樂人|歌手|歌星|作家|記者|小說家|文藝|編劇|藝人|導演|表演者",
    "sport": r"運動員|體育選手|球員|職業運動|足球員|教練",
    "medical": r"醫生|醫師|外科醫師|醫護|醫療人員|護士|中醫|醫務|牙醫",
    "science": r"科學家|科研|研究員|學者|物理學家",
    "politics": r"政治家|政治人物|政客|議員|從政|政治工作",
    "military": r"軍人|軍官|軍職|軍隊|入伍|從軍",
    "public_service": r"公務員|公職|政府人員|政府部門|警察|警員|消防員",
    "teacher": r"教師|老師|教書|教育工作|教授",
    "finance": r"金融|銀行|證券|會計|財務人員|股票經紀|保險",
    "technical": r"工程師|技術員|建築師|電腦|程式設計|資訊科技|技工",
    "lawyer": r"律師|法官|法律工作|法律界",
    "religion": r"宗教|出家|修道|僧侶|神職人員",
    "relationship": r"戀愛|分手|拍拖|感情破裂|初戀|相戀|外遇|婚外情",
    "accident": r"火災|水災|地震|天災|罹難|重大災難",
    "stable": r"沒有特別|一切如常|平安無事|無大事|無事發生|沒有變動",
}
TOKENS = re.compile(
    "|".join(f"(?P<{domain}>{pattern})" for domain, pattern in LEXICON.items())
)
YEAR = re.compile(
    r"(?<!\d)((?:1[6789]|20)\d\d)\s*年?(?:\s*(?:至|到|~|－|-|—)\s*((?:1[6789]|20)\d\d)\s*年?)?"
)
AGE = re.compile(r"(?<!\d)(\d{1,3})\s*歲?(?:至|到|~|-)?(\d{1,3})?\s*歲")
NUMBER = re.compile(
    r"([0-9]+(?:\.[0-9]+)?|[一二兩三四五六七八九十])\s*(億|萬|千|百|元|名|個|位|次|人|胎|子|女|宗|場|間)"
)
NEG = re.compile(
    r"(?:沒有|從未|並無|未曾|無|不曾|未|不|非|否認)(?:任何|發生|曾經|曾|過|再|是|做過|從事|接受|有過|有|經歷|進行|患上|遭遇|出現){0,3}$"
)
DANGEROUS = re.compile(
    r"答案|正解|命盤|命主生於|出生|生辰|生於|生于|籍貫|經度|緯度|時柱|八字|四柱|[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥]{1}\s*[甲乙丙丁戊己庚辛壬癸]|https?://|<[^>]+>|(?:\d{4}[/.-]\d{1,2}[/.-]\d{1,2})"
)
DIGIT = {
    "一": 1,
    "二": 2,
    "兩": 2,
    "三": 3,
    "四": 4,
    "五": 5,
    "六": 6,
    "七": 7,
    "八": 8,
    "九": 9,
    "十": 10,
}
UNIT = {"億": 1e8, "萬": 1e4, "千": 1e3, "百": 1e2}


def option_text(option: str) -> str:
    if type(option) is not str or len(option) > 500:
        raise ValueError("只允許已隔離的選項字串")
    s = unicodedata.normalize("NFKC", option).strip()
    if DANGEROUS.search(s):
        raise ValueError("禁止題解、出生資料或個案背景")
    return re.sub(r"^\s*[\(（]?[A-Ea-e][\)）:.\s、\-]+", "", s).strip()


def _number(s):
    m = NUMBER.search(s)
    if not m:
        return None
    return float(DIGIT[m[1]] if m[1] in DIGIT else m[1]) * UNIT.get(m[2], 1)


def parse_option(option: str) -> tuple[Atom, ...]:
    """不能辨識時回傳空集合，不從年份、性別或題庫猜測事件。"""
    text = option_text(option)
    out = []
    for phrase in re.split(r"[,，。;；、\n]|(?:以及|然後|同時|並且|並於)", text):
        years = list(YEAR.finditer(phrase))
        if len(years) > 1:
            return ()
        m = years[0] if years else None
        window = (int(m[1]), int(m[2] or m[1])) if m else None
        if window and window[0] > window[1]:
            return ()
        age = AGE.search(phrase)
        age_window = (int(age[1]), int(age[2] or age[1])) if age else None
        if age_window and (age_window[0] > age_window[1] or age_window[1] > 120):
            return ()
        magnitude = _number(phrase)
        for token in TOKENS.finditer(phrase):
            polarity = (
                -1
                if NEG.search(phrase[: token.start()].strip()) or token[0] == "未婚"
                else 1
            )
            domain = token.lastgroup
            if domain == "death" and re.search(
                r"父|母|兄|弟|姊|姐|妹|夫|妻|配偶|伴侶|親人|子女|兒子|女兒|家人",
                phrase[: token.start()],
            ):
                domain = "relative_death"
            if domain == "death_u60":
                age_window = (0, 59)
            out.append(Atom(domain, window, polarity, magnitude, age_window))
    return tuple(dict.fromkeys(out))


def surface_scores(options):
    """固定文字表面基準。無學習也無位置權重。"""
    if not 2 <= len(options) <= 12:
        raise ValueError("選項數有誤")
    scores = []
    for option in options:
        s = option_text(option)
        digits = sum(c.isdigit() for c in s)
        exact = len(re.findall(r"年|月|次|位|萬|歲|首次|至少|超過", s))
        absolute = len(re.findall(r"必然|絕對|從來|一定|全部|永遠", s))
        scores.append(
            0.15 * math.log1p(len(s))
            + 0.02 * min(8, digits)
            + 0.04 * min(3, exact)
            - 0.10 * absolute
        )
    return tuple(scores)
