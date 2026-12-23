"""主辦方來源白名單、頁面淨化與位元組封存。不得回顯題目或答案。"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote

import requests
from bs4 import BeautifulSoup

HOST = "https://hkjfma.org/"
PAGES = {
    2010: [71, 33],
    2011: [74, 35],
    2012: [69, 36],
    2013: [67, 38],
    2014: [66, 30],
    2015: [65],
    2016: [64, 63],
    2017: [61, 14],
    2018: [46, 58],
    2019: [56, 55],
    2020: [49, 48],
    2021: [40, 23],
    2022: [22],
    2023: [21, 16],
    2024: [15],
    2025: [6, 2],
    2026: [1],
}


def approved(url: str, media: bool = False) -> str:
    u = urlsplit(urljoin(HOST, url))
    path = unquote(u.path)
    if (
        u.scheme not in {"http", "https"}
        or u.netloc not in {"hkjfma.org", "www.hkjfma.org"}
        or u.query
        or ".." in path
        or "\\" in path
        or not path.startswith("/")
        or not re.fullmatch(r"/[\w\u3400-\u9fff%/()（）.、_–—，,。+~&。\- ]*", path)
        or path.lower().startswith(("/wp-admin", "/wp-login", "/xmlrpc"))
        or media
        and not re.fullmatch(
            r"/wp-content/uploads/20\d\d/\d\d/[^/]+\.(?:png|jpe?g|pdf|webp)", path, re.I
        )
    ):
        raise ValueError("主辦方來源不在允許範圍")
    return HOST + u.path.lstrip("/")


def sanitize(raw: bytes) -> BeautifulSoup:
    soup = BeautifulSoup(raw, "html.parser", from_encoding="utf-8")
    for tag in soup.select(
        "script,style,noscript,nav,footer,header,aside,form,iframe,object,embed,"
        '#footer,.footer,#sidebar,#comments,.menu,.navigation,[role="navigation"],'
        '[role="contentinfo"],.postmetadata,.entry-meta,[hidden]'
    ):
        tag.decompose()
    return soup


def body(raw: bytes) -> BeautifulSoup:
    soup = sanitize(raw)
    sections = soup.select(".entry-content, .post-content, div.entry") or soup.select("main,article")
    if not sections:
        raise ValueError("主辦方網頁正文格式改變")
    return BeautifulSoup("".join(map(str, sections)), "html.parser")


def attachments(soup: BeautifulSoup) -> list[str]:
    urls = []
    for tag in soup.select("a[href],img[src]"):
        try:
            url = approved(tag.get("href") or tag["src"], media=True)
        except ValueError:
            continue
        if url not in urls:
            urls.append(url)
    return urls


def fetch(url: str, cache: Path, *, media=False, offline=False) -> tuple[bytes, dict]:
    url = approved(url, media)
    key = hashlib.sha256(url.encode()).hexdigest()
    cache.mkdir(parents=True, exist_ok=True)
    p = cache / key
    limit = 24_000_000 if media else 1_000_000
    if not p.exists() and not offline:
        target = url
        for _ in range(4):
            with requests.get(
                target,
                headers={"User-Agent": "qimen-lab/0.1 (academic verification)"},
                timeout=(10, 35),
                stream=True,
                allow_redirects=False,
            ) as r:
                if r.is_redirect:
                    target = approved(urljoin(target, r.headers["Location"]), media)
                    continue
                r.raise_for_status()
                raw = r.raw.read(limit + 1, decode_content=True)
                if (
                    r.status_code != 200
                    or not 0 < len(raw) <= limit
                    or media
                    and not raw.startswith((b"\xff\xd8", b"\x89PNG", b"%PDF", b"RIFF"))
                ):
                    raise ValueError("附件大小或格式異常")
                with p.open("xb") as f:
                    f.write(raw)
                break
        else:
            raise ValueError("重新導向次數過多")
    data = p.read_bytes()
    return data, {"url": url, "bytes": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def pages(root: Path):
    index = json.loads((root / "data/raw/fate-bench/data/raw/hkjfma/_pages_index.json").read_bytes())
    urls = {row["n"]: row["url"] for row in index}
    for year, refs in PAGES.items():
        for ref in refs:
            yield year, ref, approved(urls[ref])


def organizer_snapshot(root: Path, *, offline=True) -> dict:
    """官方站、指定存檔與場刊連結。哈希改變一律停止，禁止靜默更新。"""
    from qimen_lab.sources import require_packaging

    require_packaging(root)
    data = {}
    cache = root / "data/raw/hkjfma"
    cache.mkdir(parents=True, exist_ok=True)
    for spec in json.loads((root / "configs/organizer.lock.json").read_bytes()):
        url = spec["url"]
        key = spec["id"]
        u = urlsplit(url)
        if key in data or u.scheme != "https" or not 0 < spec["bytes"] <= 1_000_000:
            raise ValueError("官方快照索引有誤")
        if spec["kind"] == "archive":
            if (
                u.netloc != "web.archive.org"
                or not re.fullmatch(
                    r"/web/\d{14}/http://(?:www\.)?forum\.hkjfma\.org/discuz/forum\.php", u.path
                )
                or not re.fullmatch(r"mod=viewthread&tid=\d+(&extra=page%3D1)?", u.query)
            ):
                raise ValueError("非指定的主辦方存檔")
        elif key == "booklet2025":
            if url != "https://flipbookstud-jnc7rmvw.manus.space/book/ygTgpKXT4UAB":
                raise ValueError("場刊連結不符")
        elif spec["kind"] == "metadata":
            if u.netloc != "hkjfma.org" or u.path != "/wp-json/wp/v2/media":
                raise ValueError("非媒體索引")
        else:
            approved(url, spec["kind"] == "image")
        f = cache / hashlib.sha256(url.encode()).hexdigest()
        if not f.exists() and not offline:
            import time

            with requests.get(url, stream=True, allow_redirects=False, timeout=(10, 45)) as r:
                if r.status_code != 200:
                    raise ValueError(f"主辦方來源 {key} HTTP {r.status_code}")
                raw = r.raw.read(spec["bytes"] + 1, decode_content=True)
            time.sleep(0.3)
        else:
            raw = f.read_bytes()
        if len(raw) != spec["bytes"] or hashlib.sha256(raw).hexdigest() != spec["sha256"]:
            raise ValueError(f"主辦方快照校驗失敗 {key}")
        if not f.exists():
            with f.open("xb") as out:
                out.write(raw)
        data[key] = (spec, raw)
    return data


def check_posts(snapshot: dict) -> dict:
    """先核實每頁、附件鏈及發布日期；逐題核對由封裝器執行。"""
    s = snapshot
    scope = {}
    for year, refs in PAGES.items():
        pages_for_year = [body(s[f"page{ref}"][1]) for ref in refs]
        content = sum(len(doc.get_text(strip=True)) for doc in pages_for_year)
        files = set(u for doc in pages_for_year for u in attachments(doc))
        if not (content or files):
            raise ValueError(f"正文及附件均缺失 {year}")
        scope[year] = {"pages": refs, "attachments": len(files), "text_length": content}
        if year in (2018, 2019, 2020, 2022, 2023, 2024, 2026):
            if any(
                meta["url"] not in files
                for meta, _ in s.values()
                if meta["year"] == year and meta["kind"] == "image"
            ):
                raise ValueError(f"主辦方附件不符 {year}")
    if not body(s["post2023"][1]).get_text(strip=True):
        raise ValueError("第十四屆主題頁不符")
    book = body(s["page2"][1])
    if not any(a.get("href") == s["booklet2025"][0]["url"] for a in book.select("a[href]")):
        raise ValueError("第十六屆場刊引用不符")
    for yr, suffix, date in [
        (2025, "", "2025-08-09"),
        (2026, "", "2026-08-08"),
        (2026, "b", "2026-08-10"),
    ]:
        entries = json.loads(s[f"wp{yr}"][1])
        img = s[f"media{yr}{suffix}"][0]
        if not any(
            t["source_url"] == img["url"]
            and t["date"].startswith(date)
            and (yr != 2025 or t["id"] == 11491)
            for t in entries
        ):
            raise ValueError("主辦方附件日期不符")
    return scope
