"""用真實發現區的結構化終點核對中文條件詞組及模型支援。無題庫或個人文本來源。"""

from __future__ import annotations

from collections import Counter
from functools import cache

import numpy as np
import pandas as pd

from ..natal.moments import asdate
from ..research.execution import dump
from ..semantics import Atom
from ..terminal.options import options_only
from ..terminal.projection import Item, events, project_all
from ..terminal.transfer import M, S, subject
from ..vault import ensure
from .execution import check, write_once
from .outcomes import TIMED, rank
from .partition import active, discovery, guard
from .protocol import REPORT
from .transfer import LIFE

WORDS = {
    "marriage": "結婚",
    "divorce": "離婚",
    "birth_child": "子女誕生",
    "enrolment": "入學",
    "graduate": "畢業",
    "position": "就任",
    "award": "獲獎",
    "health": "生病",
    "conviction": "定罪",
    "country_move": "跨國遷居",
    "fatal_accident": "意外死亡",
    "acute_fatal": "死於心肌梗塞或中風",
}
FIXED = {
    "spouse": ("曾結婚", "未曾結婚"),
    "divorced": ("離婚", "婚姻因死亡結束"),
    "parent": ("有子女", "無子女"),
    "degree": ("學士", "碩士", "博士"),
    "medical_record": ("患病", "定罪"),
    "accidental": ("意外死亡", "自然死亡"),
    "acute_cause": ("死於心肌梗塞或中風", "死於癌症"),
    "wealth_up": ("淨資產上升", "淨資產下降"),
}
LABELS = {
    "spouse": ("marriage", "marriage"),
    "divorced": ("divorce", "union_death"),
    "parent": ("birth_child", "birth_child"),
    "degree": ("bachelor", "master_degree", "doctorate"),
    "medical_record": ("health", "conviction"),
    "accidental": ("fatal_accident", "natural_death"),
    "acute_cause": ("acute_fatal", "cancer_fatal"),
    "wealth_up": ("wealth_up", "wealth_down"),
}
SCHEMA = REPORT / "open_mapping.json"
CHECK = REPORT / "transfer_rehearsal.json"


@cache
def context(name, year):
    """先按欄位規格生成無人名、無個人答案的候選詞組，語意介面不接收標籤。"""
    if name == "which":
        stem = f"{year}年發生何事？"
        words = list(WORDS.values())
        expected = [Atom(k, (year, year)) for k in WORDS]
    elif name.startswith("when_"):
        domain = name[5:]
        stem = "哪一年" + WORDS[domain] + "？"
        yrs = range(year // 5 * 5, year // 5 * 5 + 5)
        words = [str(y) + "年" for y in yrs]
        expected = [Atom(domain, (y, y)) for y in yrs]
    else:
        stem = f"{year}年" if year else "最高學歷" if name == "degree" else ""
        words = FIXED[name]
        expected = [
            Atom(
                k,
                (year, year) if year else None,
                -1 if i == 1 and name in ("spouse", "parent") else 1,
            )
            for i, k in enumerate(LABELS[name])
        ]
    q = options_only(words, stem=stem)
    target = tuple((a,) for a in expected)
    return (
        q,
        bool(q.complete and q.semantic.statements == target),
        options_only(words).semantic.statements == target,
    )


def people():
    """每人取同一個登記的實際終點，兩個學位層次及十二個競爭類別均去重。"""
    ensure(tuple(WORDS) == TIMED, "事件類別次序不符")
    identity = ["uid", "date", "sex", "event_year"]
    frame = None
    labels = []
    for key in WORDS:
        d = discovery("which_" + key)
        if frame is None:
            frame = d[identity].copy()
        ensure(frame.equals(d[identity]), "類別共享抽樣不一致")
        labels.append(d.y.to_numpy())
    classes = np.column_stack(labels)
    ensure((classes.sum(axis=1) == 1).all(), "已觀察類別不唯一")
    frame["entry"] = np.array(TIMED)[np.argmax(classes, axis=1)]
    for row in frame.itertuples(index=False):
        yield row, "which", row.entry
        yield row, "when_" + row.entry, row.entry
    for name in FIXED:
        if name == "degree":
            d = pd.concat(
                [discovery(k)[identity[:3]] for k in ("degree_high", "degree_doctor")]
            ).drop_duplicates()
        else:
            d = discovery(name)
        if "event_year" not in d:
            d = d.assign(event_year=0)
        ensure(d.uid.is_unique, "靜態記錄重複")
        for row in d[identity].itertuples(index=False):
            yield row, name, name


def case(row):
    return dict(
        subject_id=row.uid,
        datetime=asdate(row.date).isoformat(),
        gender={0: "", 1: "male", 2: "female"}[row.sex],
    )


def census():
    totals = {}
    seen = set()
    selected = {}
    for row, task, key in people():
        if not task.startswith("when_"):
            ensure(row.uid not in seen, "跨任務重複計人")
            seen.add(row.uid)
        q, ok, old = context(task, row.event_year)
        m, _ = events(q, subject(case(row)))
        if task == "which" and m is not None:
            ensure(
                m[TIMED.index(key)][0][0] == ("which_" + key, row.event_year, 0),
                "類別欄位錯置",
            )
        if task.startswith("when_") and m is not None:
            ensure(m[row.event_year % 5][0][0] == (task, row.event_year, 0), "年序錯置")
        code = "which_" + key if task == "which" else task
        g = totals.setdefault(code, Counter())
        g.update(
            n=1, parsed=int(ok), without=int(old), mapped=int(ok and m is not None)
        )
        # 每個表按獨立 UID 雜湊選定首例，不看模型或真實命中。
        if task not in selected or rank("rehearsal", row.uid) < rank(
            "rehearsal", selected[task].uid
        ):
            selected[task] = row

    def group(k):
        return (
            "when"
            if k.startswith("when_")
            else "which"
            if k.startswith("which_")
            else "status"
        )

    def combined(*sections):
        z = Counter()
        for k, v in totals.items():
            if group(k) in sections:
                z.update(v)
        return dict(z)

    primary = combined("which", "status")
    ensure(primary["n"] == len(seen), "受試者分母錯誤")
    out = dict(
        scope="Zone 1 發現區實際終點的受控中文詞組。測語義、年齡資格和模型支援，無自然人題面或命中率。",
        primary=primary,
        which=combined("which"),
        when=combined("when"),
        status=combined("status"),
        by_task=totals,
    )
    return out, selected


def numerical(selected):
    """固定子集作數值重建，無姓名、無結果輸入，不比較命中或調參。"""
    for name in active():
        check(name)
    people_map = {}
    items = []
    parsed = []
    tasks = []
    for i, (task, row) in enumerate(sorted(selected.items())):
        q, _, _ = context(task, row.event_year)
        people_map[row.uid] = case(row)
        items.append(
            Item(f"open-{i}", row.uid, None, 0, None, len(q.semantic.statements))
        )
        parsed.append(q)
        tasks.append(task)
    stamps = []
    fc = project_all(items, parsed, list(people_map.values()), stamps.append)
    ensure(
        len(stamps) == 1
        and fc.p.shape[:3] == (M, len(items), S)
        and np.allclose(fc.p.sum(axis=-1), 1.0)
        and not fc.exact.any(),
        "匿名重建失敗",
    )
    ensure(
        np.allclose(fc.p[:1], fc.p[0:1, :, 0:1])
        and np.allclose(fc.p[3 : M - len(LIFE)], fc.p[0:1]),
        "原始日級路線不應改變新領域先驗",
    )
    changed = np.max(abs(fc.p[-len(LIFE) :, :, 0] - fc.p[0, :, 0]), axis=(0, 2)) > 1e-12
    return dict(
        scope="固定選取的發現區記錄，量測數值變動，不使用答案或報告命中率。",
        **stamps[0],
        task_count=len(tasks),
        mapped_tasks=[
            k for k, v in zip(tasks, fc.reasons, strict=True) if v == "完整投影"
        ],
        changing_tasks=[k for k, v in zip(tasks, changed, strict=True) if v],
        methods=LIFE,
    )


def record(path, values):
    data = dump(values)
    if path.exists():
        ensure(path.read_bytes() == data, "既有支援率或承諾有變")
    else:
        write_once(path, data)


def audit(*, numeric=True):
    guard()
    info, selected = census()
    record(SCHEMA, info)
    for item in ("primary", "which", "when", "status"):
        print(item, info[item], flush=True)
    if numeric:
        result = numerical(selected)
        record(CHECK, result)
        print(
            "轉移範例",
            result["n"],
            "對應",
            result["mapped"],
            "機率變動",
            result["changes"],
            flush=True,
        )
