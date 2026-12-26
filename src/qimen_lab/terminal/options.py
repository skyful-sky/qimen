"""隔離後的選項介面，只接受一題的選項及可選題幹。"""

import re
from dataclasses import dataclass

from ..bridge import Question, prepare
from ..option_filter import minimize

UNSAFE = re.compile(r"[·父母兄弟姊姐妹夫妻]|配偶|伴侶|家人|親人")


# 部分詞能正確辨識領域，但比公開紀錄的定義更窄，禁止向下推論。
NARROW = re.compile(
    r"住院|入院|癌症(?!身故)|重病|腫瘤|病危|健康問題|入讀大學|大學入學|進入大學|大學畢業"
    r"|再婚|初婚|已婚|未婚|婚禮|生下|首胎|兒子|女兒|生女|生兒|誕下|生產|生育"
    r"|首次|至少|超過|判刑|任職|死於心肌梗死|死於腦中風|死於心肌梗塞(?!或)"
)


@dataclass(frozen=True)
class Parsed:
    semantic: Question
    complete: bool
    narrow: bool = False


def options_only(options, *, stem=None):
    q = prepare(options, stem=stem)
    complete = not q.blocked and all(q.statements)
    if complete:
        complete = not any(UNSAFE.search(minimize(x)) for x in options)
    narrow = False
    if complete:
        masked = [minimize(v) for v in options]
        if stem is not None:
            masked.append(minimize(stem))
        narrow = any(
            NARROW.search(v.replace("死於癌症", "").replace("開始任職", ""))
            for v in masked
        )
    return Parsed(q, complete, narrow)
