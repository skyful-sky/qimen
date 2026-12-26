"""詞彙層前置隔離。無資料來源、檔案、網路或個案介面。"""

import re

from .semantics import AGE, NUMBER, TOKENS, YEAR, option_text

DATE = re.compile(
    r"\d{3,4}\s*年\s*\d{1,2}\s*月\s*\d{1,2}\s*[日號]?|\d{1,2}[:時]\d{1,2}|公曆|農曆|生年|生時|地址|陽曆|陰曆|西曆|正確選項|參考解答"
)
GRAMMAR = re.compile(
    r"何者|哪年|哪一年|何年|哪一項|何時|哪個|何事|何種|哪種|父親|母親|父|母|兄|弟|姊|姐|妹|丈夫|妻子|配偶|伴侶|親人|家人|沒有|從未|並無|未曾|無|不曾|未|否認|不|非|任何|發生|曾經|曾|過|再|是|做過|從事|接受|有過|有|經歷|進行|患上|遭遇|出現|以及|然後|同時|並且|並於|首次|至少|超過|必然|絕對|從來|一定|全部|永遠|[,，。;；、\n\s]"
)


def minimize(value: str) -> str:
    """剔除所有非語法字詞，保留原長度而不傳遞未知字元。完整日級日期一律退回。"""
    text = option_text(value)
    if (
        DATE.search(text)
        or re.search(
            r"(?<!\d)(?:1[6789]|20)\d{2}\s*(?:年\s*)?(?:生(?!育|子|下|病|女|產|兒|小孩|孩子)|誕生)"
            r"|\d{4}\s*(?:[/.]\s*\d|-\s*(?!(?:1[6789]|20)\d\d(?!\d))\d)|\d{1,2}\s*[月]\s*\d{1,2}\s*[日號]"
            r"|[東西南北][經緯]|履歷|原籍|現居|現住|標準答案|(?i:answer\b|correct\s+option)|(?:正確|正确|解答|選項為|選項是|選擇|得分|選)[：:\s]*[A-Ea-e](?![A-Za-z])",
            text,
        )
        or re.search(
            r"(?<!\d)\d{8}(?!\d)|[零〇一二三四五六七八九]{4}年.{1,3}月|[0-9]{1,2}[/.-][0-9]{1,2}[/.-]\d{4}|\d{4}年\d{1,2}月|\d{1,2}時\d{1,2}分",
            text,
        )
    ):
        raise ValueError("時間或背景資訊不進入語意層")
    masked = ["·"] * len(text)
    for pattern in (TOKENS, AGE, YEAR, NUMBER, GRAMMAR):
        for m in pattern.finditer(text):
            masked[m.start() : m.end()] = m[0]
    return "".join(masked)
