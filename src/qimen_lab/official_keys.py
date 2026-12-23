"""封裝期專用。辨識器只接收官方頁面或表格，不接觸轉錄鍵、命盤或模型。"""

from functools import lru_cache
import hashlib
from importlib.util import find_spec
from pathlib import Path
import re
from unicodedata import normalize

from qimen_lab.organizer import body, sanitize
from qimen_lab.sources import require_packaging

# 以格線擷取手寫表格，像素原點為左上，末兩項為每千像素的橫、縱漂移。
grids = {
    2018: (
        [200, 289, 380, 469, 560, 640],
        [135, 228, 320, 412, 503, 597, 688, 782, 877],
        [2, 4, 8, 8, 10, 11],
        -5,
    ),
    2022: (
        [241, 346, 450, 555, 661, 756],
        [160, 266, 371, 477, 584, 690, 798, 904, 1012],
        [2, 0, 3, 5, 6, 10],
        0,
    ),
    2023: (
        [411, 600, 792, 982, 1170, 1360],
        [288, 479, 673, 871, 1068, 1268, 1471, 1676, 1880],
        [-6, 0, 5, 9, 14, 19],
        -1,
    ),
    2024: (
        [241, 400, 557, 716, 875, 1029],
        [150, 308, 466, 629, 794, 959, 1127, 1290, 1457],
        [6, 10, 12, 15, 20, 24],
        -9,
    ),
    2025: (
        [336, 502, 666, 833, 997, 1141],
        [236, 396, 559, 727, 893, 1063, 1231, 1399, 1566],
        [10, 12, 15, 18, 20, 24],
        -13,
    ),
    2026: (
        [319, 450, 582, 713, 842, 959],
        [306, 430, 558, 689, 821, 956, 1093, 1230, 1369],
        [-1, 0, 10, 17, 24, 29],
        -8,
    ),
}


def _crops(yr, image):
    import cv2
    import numpy as np

    xs, ys, sk, dy = grids[yr]
    a = cv2.imdecode(np.frombuffer(image, np.uint8), cv2.IMREAD_GRAYSCALE)
    h, w = a.shape
    for y1, y2 in zip(ys, ys[1:]):
        for k, (x1, x2) in enumerate(zip(xs, xs[1:])):
            y0 = (y1 + y2) / 2 - h / 2
            u = int(x1 + y0 * sk[k] / 1000)
            v = int(x2 + y0 * sk[k + 1] / 1000)
            shift = round(((x1 + x2) / 2 - w / 2) * dy / 1000)
            box = a[y1 + shift : y2 + shift, u:v]
            yield cv2.resize(box, (128, 128), interpolation=cv2.INTER_CUBIC)


@lru_cache
def _ocr():
    import onnxruntime as ort

    p = Path(find_spec("rapidocr_onnxruntime").origin).parent / "models/ch_PP-OCRv4_rec_infer.onnx"
    if (
        hashlib.sha256(p.read_bytes()).hexdigest()
        != "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b"
    ):
        raise ValueError("非預登記辨識器")
    opt = ort.SessionOptions()
    opt.inter_op_num_threads = 1
    opt.intra_op_num_threads = 1
    opt.log_severity_level = 3
    session = ort.InferenceSession(str(p), sess_options=opt, providers=["CPUExecutionProvider"])
    alph = [""] + session.get_modelmeta().custom_metadata_map["character"].splitlines() + [" "]
    return session, alph


def _score(comp):
    import cv2
    import numpy as np

    session, alph = _ocr()
    x = np.stack([cv2.resize(m, (48, 48), interpolation=cv2.INTER_AREA) for m in comp])
    x = x.astype("float32") / 127.5 - 1
    x = np.pad(x, ((0, 0), (0, 0), (0, 48)))
    x = np.repeat(x[:, None, :, :], 3, axis=1)
    pred = np.vstack(
        [
            session.run(None, {session.get_inputs()[0].name: a})[0]
            for a in np.array_split(x, (len(comp) + 15) // 16)
        ]
    )
    return pred[:, :, [alph.index(c) for c in "ABCD"]].max(axis=1)


def _prepare(a):
    import cv2
    import numpy as np

    # 去除格線及小字題號，按連通元件取主字形。
    d = a[27:120, 9:122]
    gray = cv2.normalize(d, None, 0, 255, cv2.NORM_MINMAX)
    f = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)[1]
    _, lab, stats, _ = cv2.connectedComponentsWithStats(f)
    b = np.zeros_like(f)
    for i, (x, y, w, h, m) in enumerate(stats[1:], 1):
        if m < 30 or h < 8 or x + w <= 13 or x >= 103 or w > 105:
            continue
        b[lab == i] = 255
    x, y, w, h = cv2.boundingRect(b)
    if not h:
        raise ValueError("格中無字形")
    b = 255 - b[y : y + h, x : x + w]
    pairs = [
        (8, b),
        (4, cv2.erode(b, np.ones((2, 2), np.uint8))),
        (13, cv2.erode(b, np.ones((3, 3), np.uint8))),
    ]
    return [
        cv2.copyMakeBorder(c, pad, pad, pad, pad, cv2.BORDER_CONSTANT, value=255) for pad, c in pairs
    ]


def _image_keys(yr, image):
    arr = [part for a in _crops(yr, image) for part in _prepare(a)]
    s = _score(arr).reshape(40, 3, 4)
    best = s.mean(axis=1).argmax(axis=1)
    cert = (s.argmax(axis=2) == best[:, None]).sum(axis=1)
    prob = s.mean(axis=1).max(axis=1)
    return [
        "ABCD"[c] if votes >= 2 and score >= 0.01 else None
        for c, votes, score in zip(best, cert, prob, strict=True)
    ]


def _text_keys(yr, raw, n):
    # 第 1 屆各組均以 1 起算，其他屆按全屆題號。僅接受順序完整的答案列。
    docs = sanitize(raw).select(".t_f") if yr in {2015, 2016} else [body(raw)]
    expected = [1, 2, 3] * 3 if yr == 2010 else list(range(1, n + 1))
    candidates = []
    for doc in docs:
        text = normalize("NFKC", doc.get_text(" ", strip=True)).upper()
        hits = list(re.finditer(r"(?<!\d)([1-9]\d?)\s*[).:、-]?\s*([A-E])(?![A-Z])", text))
        if [int(k[1]) for k in hits[-n:]] != expected:
            continue
        keys = []
        for hit in hits[-n:]:
            # 公告若容許兩個答案，不能視為單一權威鍵。
            multiple = re.match(r"[\s/或、]+[A-E](?![A-Z])", text[hit.end() :])
            keys.append(None if multiple else hit[2])
        candidates.append(keys)
    if len(candidates) != 1:
        raise ValueError(f"主辦方鍵列不唯一 {yr}")
    return candidates[0]


def extract(root: Path, snapshot: dict) -> dict:
    """僅供受隔離的封裝程序使用，禁止資料列輸出。"""
    require_packaging(root)
    import json

    protocol = json.loads((root / "configs/official_policy.json").read_bytes())
    counts = {2010: 9, 2011: 15, 2012: 15, 2013: 16, 2015: 35, 2016: 35}
    keys = {}
    for year, ref in protocol["official_html"].items():
        key = ref if isinstance(ref, str) else f"page{ref}"
        keys[int(year)] = _text_keys(int(year), snapshot[key][1], counts[int(year)])
    for year in protocol["official_images"]:
        keys[int(year)] = _image_keys(int(year), snapshot[f"media{year}"][1])
    return keys
