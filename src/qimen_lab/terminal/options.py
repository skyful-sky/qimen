"""隔離後的選項介面，只接受一題選項字串序列。"""

import re
from dataclasses import dataclass

from ..bridge import Question, prepare
from ..option_filter import minimize

UNSAFE = re.compile(r"[·父母兄弟姊姐妹夫妻]|配偶|伴侶|家人|親人")


@dataclass(frozen=True)
class Parsed:
    semantic: Question
    complete: bool


def options_only(options):
    q = prepare(options)
    complete = not q.blocked and all(q.statements)
    if complete:
        complete = not any(UNSAFE.search(minimize(x)) for x in options)
    return Parsed(q, complete)
