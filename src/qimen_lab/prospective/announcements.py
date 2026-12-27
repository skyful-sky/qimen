"""僅記錄官網公告的時間、編號與摘要。頁面文字不傳給推論層，也不追蹤超連結。"""

import re
from datetime import timedelta
from html.parser import HTMLParser

from .core import instant, sha, stamp, uid
from .markets import INVALID

HOME = "https://hkjfma.org/"
POSTS = HOME + "wp-json/wp/v2/posts"
CONTEST = re.compile(r"算命(?:師|家)?(?:大賽|比賽)")
ENTRY = re.compile("題目|賽題|試題|出題|答題|參賽|截止")
AFTER = re.compile("正解|答案|得獎|賽果|頒獎|優勝|冠軍|成績|解答公[布佈]")
YEAR = re.compile(r"20\d{2}")


class Visible(HTMLParser):
    blocked = frozenset(
        {
            "script",
            "style",
            "nav",
            "footer",
            "aside",
            "iframe",
            "noscript",
            "svg",
            "template",
            "form",
            "object",
        }
    )
    void = frozenset(
        {
            "br",
            "hr",
            "img",
            "meta",
            "input",
            "link",
            "source",
            "area",
            "base",
            "col",
            "embed",
            "param",
            "track",
            "wbr",
        }
    )

    def __init__(self, home=False):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.home = home
        self.lines = [""]

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        active, skip = self.stack[-1][1:] if self.stack else (not self.home, False)
        classes = (attrs.get("class") or "").split()
        active = active or ("entry-content" in classes and tag in {"div", "article"})
        skip = (
            skip
            or tag in self.blocked
            or attrs.get("role") in ("contentinfo", "navigation")
            or (
                any(
                    re.search(
                        r"(^|[-_])(menu|nav|navigation|footer|sidebar)($|[-_])",
                        v,
                        re.IGNORECASE,
                    )
                    for v in [*classes, attrs.get("id") or ""]
                )
            )
        )
        if tag not in self.void:
            self.stack.append((tag, active, skip))
        if (
            active
            and not skip
            and tag in ("p", "br", "h1", "h2", "h3", "h4", "li", "div", "tr")
        ):
            self.lines.append("")

    def handle_endtag(self, tag):
        for j in range(len(self.stack) - 1, -1, -1):
            if self.stack[j][0] == tag:
                del self.stack[j:]
                break

    def handle_data(self, s):
        active, skip = self.stack[-1][1:] if self.stack else (not self.home, False)
        if active and not skip:
            self.lines[-1] += s

    def text(self, html):
        self.feed(html)
        self.close()
        return [s for a in self.lines if (s := re.sub(r"\s+", "", a))]


def observe(home, posts, now):
    """只提示近期賽題線索，無法證實仍開放時不計分。不接受歷屆答案頁。"""
    found = []
    lines = Visible(home=True).text(home)
    for line in lines:
        years = {int(s) for s in YEAR.findall(line)}
        if (
            CONTEST.search(line)
            and ENTRY.search(line)
            and not AFTER.search(line)
            and years & {now.year, now.year + 1}
        ):
            found.append({"site": "home", "sha256": sha(line.encode())})
    for post in posts:
        try:
            title = "".join(Visible().text(post["title"]["rendered"]))
            published = instant(post["date_gmt"] + "Z")
            if (
                now - timedelta(days=90) <= published <= now
                and CONTEST.search(title)
                and not AFTER.search(title)
            ):
                found.append(
                    {
                        "site": "post",
                        "id": uid(post["id"]),
                        "posted": stamp(published),
                        "sha256": sha(title.encode()),
                    }
                )
        except INVALID:
            continue
    return {
        "home_blocks": len(lines),
        "recent_posts": len(posts),
        "candidates": found[:20],
    }
