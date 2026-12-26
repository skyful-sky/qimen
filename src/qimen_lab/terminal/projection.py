"""先完成無背景的選項解析，再由模型層作事件投影。沒有答案參數。"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass

import numpy as np
from scipy.special import softmax

from ..vault import ensure
from .options import Parsed
from .transfer import M, S, estimate, subject, target


@dataclass(frozen=True)
class Item:
    qid: str
    sid: str
    year: int | None
    group: int
    method: str | None
    k: int


@dataclass
class Forecast:
    items: list[Item]
    p: np.ndarray
    first: np.ndarray
    reasons: list[str]
    parsed: np.ndarray
    exact: np.ndarray


def events(parsed: Parsed, person):
    """同義事件只計一次。拒絕把互斥職業或死亡窗當作獨立條件。"""
    semantic = parsed.semantic
    if semantic.blocked:
        return None, "隔離"
    if not all(semantic.statements):
        return None, "至少一項未辨識"
    if not parsed.complete:
        return None, "內容不完整或涉及親屬"
    from ..expansion.transfer import mapping

    linked = mapping(parsed, person)
    if linked is not None:
        return linked, "完整投影"
    options = []
    for atoms in semantic.statements:
        seen = {}
        for atom in atoms:
            key = target(atom, person)
            if key is None:
                return None, "無對應結果模型"
            if key in seen and seen[key] != atom.polarity:
                return None, "條件互斥"
            seen[key] = atom.polarity
        kinds = ["職業" if k[0] == "occupation" else "壽命" for k in seen]
        if len(kinds) != len(set(kinds)):
            return None, "相依或互斥事件"
        options.append(tuple(seen.items()))
    return options, "完整投影"


def probabilities(sid, surface, mapping, estimates):
    """等價於一般事件先驗加上逐條對數機率比。對所有路線和位移同時計算。"""
    k = len(surface)
    prior = np.asarray(surface)
    scores = np.broadcast_to(prior, (M, S, k)).copy()
    if mapping is not None:
        for j, atoms in enumerate(mapping):
            for (name, year, i), sign in atoms:
                p = estimates[sid, name, year][..., i]
                if name.startswith("when_"):
                    # 互斥年份的條件先驗。恰有一個候選年為真時，共同的補機率乘積消去。
                    ensure(sign == 1, "年份選項需為正向")
                    scores[:, :, j] += np.log(p) - np.log1p(-p)
                    continue
                base = p[0, 0]
                ordinary = np.log(base) if sign == 1 else np.log1p(-base)
                ratio = (np.log(p) if sign == 1 else np.log1p(-p)) - ordinary
                scores[:, :, j] += ordinary + ratio
    scores[1] = prior
    scores[2] = 0.0
    values = softmax(scores, axis=-1)
    # 所有選項一起縮放時對數比會抵消，不能讓浮點尾差改變首選。
    same = np.max(abs(values - values[0, 0]), axis=-1) <= 1e-12
    values[same] = values[0, 0]
    ensure(
        np.all(values > 0) and np.allclose(values.sum(axis=-1), 1.0), "選項機率未正規化"
    )
    return values


def top(p, item):
    """按固定雜湊打破最高機率平手，排序完全獨立於答案。"""
    order = sorted(
        range(item.k),
        key=lambda j: hashlib.sha256(f"qimen-v1|{item.qid}|{j}".encode()).digest(),
    )
    return np.asarray(order)[np.argmax(p[:, 0, :][:, order], axis=1)]


def project_all(items, parsed, people, commit):
    ensure(
        len(items) == len(parsed) and len({x.qid for x in items}) == len(items),
        "題目未對位",
    )
    ensure(
        all(
            i.k == len(q.semantic.surface) == len(q.semantic.statements)
            for i, q in zip(items, parsed, strict=True)
        ),
        "選項欄數錯誤",
    )
    cases = {v["subject_id"]: subject(v) for v in people}
    ensure(len(cases) == len(people), "人物鍵重複")
    ensure(all(i.sid in cases for i in items), "缺少匿名鍵")
    mappings = []
    needed = set()
    exact = []
    reasons = []
    for item, q in zip(items, parsed, strict=True):
        c = cases[item.sid]
        m, why = events(q, c)
        mappings.append(m)
        reasons.append(why)
        exact.append(bool(c and c.clocks))
        if m is not None:
            for option in m:
                for (name, year, _), _ in option:
                    needed.add((item.sid, name, year))
    estimates = estimate(cases, needed)
    # 第五個選項僅在實際存在時給機率，其他題保持零。
    p = np.zeros((M, len(items), S, max(x.k for x in items)))
    first = np.empty((M, len(items)), int)
    h = hashlib.sha256()
    for i, (item, q, m) in enumerate(zip(items, parsed, mappings, strict=True)):
        v = probabilities(item.sid, q.semantic.surface, m, estimates)
        p[:, i, :, : item.k] = v
        first[:, i] = top(v, item)
        h.update(
            item.qid.encode()
            + b"\0"
            + v.astype("<f8").tobytes()
            + first[:, i].astype("<i4").tobytes()
        )
    valid = np.array(
        [not q.semantic.blocked and all(q.semantic.statements) for q in parsed], bool
    )
    commit(
        dict(
            n=len(items),
            subjects=len(cases),
            series=M,
            positions=S,
            prediction_sha256=h.hexdigest(),
            parsed=int(valid.sum()),
            mapped=sum(m is not None for m in mappings),
            changes=int(
                (np.max(abs(p[3:, :, 0] - p[0, :, 0]), axis=(0, 2)) > 1e-12).sum()
            ),
            top_changes=int(np.any(first[3:] != first[0], axis=0).sum()),
        )
    )
    return Forecast(items, p, first, reasons, valid, np.array(exact))
