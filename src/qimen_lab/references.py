"""天紀定稿與地點資料。明確拒絕解讀庫，僅接受地點附件固定大小及雜湊。"""
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from qimen_lab.sources import check_engine

LOCATION = 'global-true-solar-time.jsonl.zst'
URL = 'https://github.com/Renhuai123/ziwei-doushu/releases/download/final-edition/' + LOCATION
SHA = 'dc90e2051a21c82aae13518c9bbc905286d4ed9dea7a681c92f3b8ca608974cc'
SIZE = 999250


def location_asset(root: Path, offline=True) -> Path:
    p = root / 'data/raw/geo' / LOCATION
    if not p.exists() and not offline:
        import requests
        url = URL
        for _ in range(3):
            with requests.get(url, timeout=(10, 50), stream=True, allow_redirects=False) as r:
                if r.is_redirect:
                    url = r.headers['Location']
                    if (urlsplit(url).scheme != 'https'
                            or urlsplit(url).netloc != 'release-assets.githubusercontent.com'):
                        raise ValueError('地點資料轉址不符')
                    continue
                if r.status_code != 200:
                    raise ValueError(f'地點資料下載失敗 HTTP {r.status_code}')
                raw = r.raw.read(SIZE + 1)
                if len(raw) != SIZE or hashlib.sha256(raw).hexdigest() != SHA:
                    raise ValueError('地點資料校驗失敗')
                p.parent.mkdir(parents=True, exist_ok=True)
                with p.open('xb') as fp:
                    fp.write(raw)
                break
    if p.stat().st_size != SIZE or hashlib.sha256(p.read_bytes()).hexdigest() != SHA:
        raise ValueError('地點資料摘要不符')
    return p


def locations(root: Path):
    """此表提供地點東經度，歷史偏移與夏令時間仍以 IANA 計。"""
    import zstandard
    with location_asset(root).open('rb') as f, zstandard.ZstdDecompressor().stream_reader(f) as z:
        raw = z.read(20_000_001)
    if len(raw) > 20_000_000:
        raise ValueError('超出地點表上限')
    for line in raw.splitlines():
        row = json.loads(line)
        if row['type'] == 'location':
            if not -180 <= row['lon'] <= 180:
                raise ValueError('地點經度有誤')
            yield row


def lecture_rows(root: Path):
    """只讀發布頁每列末欄的最終等級，排除候選及採納理由。"""
    from lxml import html
    base = check_engine(root, 'nishi-ziwei-biji') / 'zuizhong'
    for p in sorted(base.glob('P??.html')):
        doc = html.fromstring(p.read_text(encoding='utf-8'))
        for tag in doc.xpath('//script|//style|//nav|//aside|//header|//footer|//noscript|//*[@hidden]'):
            tag.drop_tree()
        seen = set()
        for row in doc.iter('tr'):
            key = row.get('id', '')
            if not re.fullmatch(r'块\d+-说法\d+', key):
                continue
            if key in seen or len(row) != 6:
                raise ValueError('定稿資料列重複或缺欄')
            seen.add(key)
            grade = row[-1].text_content().strip()
            if grade not in {'确定', '可能', '无法确定'}:
                raise ValueError('定稿標記不明')
            ref = f'{p.stem}#{key}'
            if grade != '确定':
                yield ref, grade, None
                continue
            selected = [c for c in row if c.get('class') in ('pick','rerun')]
            if len(selected) != 1:
                raise ValueError(f'採納欄不唯一 {ref}')
            cell = selected[0]
            for reason in cell.xpath('.//div[@class="why"]'):
                reason.drop_tree()
            text = cell.text_content().strip()
            if not text:
                raise ValueError('定稿內容為空')
            yield ref, grade, text


def confirmed(root: Path):
    for ref, grade, statement in lecture_rows(root):
        if grade == '确定':
            yield ref, statement
