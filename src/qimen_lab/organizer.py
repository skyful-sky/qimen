"""主辦方來源白名單、頁面淨化與位元組封存。不得回顯題目或答案。"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urljoin, urlsplit, unquote

import requests
from bs4 import BeautifulSoup

HOST = 'https://hkjfma.org/'
PAGES = {2010: [71, 33], 2011: [74, 35], 2012: [69, 36], 2013: [67, 38],
         2014: [66, 30], 2015: [65], 2016: [64, 63], 2017: [61, 14],
         2018: [46, 58], 2019: [56, 55], 2020: [49, 48], 2021: [40, 23],
         2022: [22], 2023: [21, 16], 2024: [15], 2025: [6, 2], 2026: [1]}


def approved(url: str, media: bool = False) -> str:
    u = urlsplit(urljoin(HOST, url))
    path = unquote(u.path)
    if (u.scheme not in {'http', 'https'} or u.netloc not in {'hkjfma.org', 'www.hkjfma.org'}
            or u.query or '..' in path or '\\' in path or not path.startswith('/')
            or not re.fullmatch(r'/[\w\u3400-\u9fff%/()（）.、_–—，,。+~&。\- ]*', path)
            or path.lower().startswith(('/wp-admin','/wp-login','/xmlrpc'))
            or media and not re.fullmatch(r'/wp-content/uploads/20\d\d/\d\d/[^/]+\.(?:png|jpe?g|pdf|webp)', path, re.I)):
        raise ValueError("主辦方來源不在允許範圍")
    return HOST + u.path.lstrip('/')


def sanitize(raw: bytes) -> BeautifulSoup:
    soup = BeautifulSoup(raw, 'html.parser', from_encoding='utf-8')
    for tag in soup.select('script,style,noscript,nav,footer,header,aside,form,iframe,object,embed,'
                           '#footer,.footer,#sidebar,#comments,.menu,.navigation,[role="navigation"],'
                           '[role="contentinfo"],.postmetadata,.entry-meta,[hidden]'):
        tag.decompose()
    return soup


def body(raw: bytes) -> BeautifulSoup:
    soup = sanitize(raw)
    sections = soup.select('.entry-content, .post-content, div.entry') or soup.select('main,article')
    if not sections:
        raise ValueError("主辦方網頁正文格式改變")
    return BeautifulSoup(''.join(map(str, sections)), 'html.parser')


def attachments(soup: BeautifulSoup) -> list[str]:
    urls = []
    for tag in soup.select('a[href],img[src]'):
        try:
            url = approved(tag.get('href') or tag['src'], media=True)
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
            with requests.get(target, headers={'User-Agent': 'qimen-lab/0.1 (academic verification)'},
                              timeout=(10, 35), stream=True, allow_redirects=False) as r:
                if r.is_redirect:
                    target = approved(urljoin(target, r.headers['Location']), media)
                    continue
                r.raise_for_status()
                raw = r.raw.read(limit + 1, decode_content=True)
                if (r.status_code != 200 or not 0 < len(raw) <= limit
                        or media and not raw.startswith((b'\xff\xd8', b'\x89PNG', b'%PDF', b'RIFF'))):
                    raise ValueError('附件大小或格式異常')
                with p.open('xb') as f:
                    f.write(raw)
                break
        else:
            raise ValueError("重新導向次數過多")
    data = p.read_bytes()
    return data, {'url': url, 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def pages(root: Path):
    index = json.loads((root / 'data/raw/fate-bench/data/raw/hkjfma/_pages_index.json').read_bytes())
    urls = {row['n']: row['url'] for row in index}
    for year, refs in PAGES.items():
        for ref in refs:
            yield year, ref, approved(urls[ref])
