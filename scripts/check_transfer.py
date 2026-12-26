"""只用公開發現資料真實職類與既有詞組核對投影，絕不把介面測試當成驗證成績。"""

from datetime import UTC, datetime

import numpy as np

from qimen_lab.data.occupations import LABELS
from qimen_lab.data.splits import ROOT, load, local_custody
from qimen_lab.natal.moments import asdate
from qimen_lab.research.execution import dump
from qimen_lab.terminal import PLAN
from qimen_lab.terminal.contest_eval import panel, shifts
from qimen_lab.terminal.options import options_only
from qimen_lab.terminal.projection import Item, project_all
from qimen_lab.terminal.transfer import S, estimate, subject
from qimen_lab.vault import ensure


def audit():
    vocab = {
        v: k
        for k, v in (
            s.split("\t")
            for s in (ROOT / "configs/option_schema.tsv").read_text().splitlines()
        )
    }
    opts = [vocab[k] for k in LABELS[:5]]
    d = load("occupation")
    rows = d[d.role < 5].groupby("role", sort=True).head(2).reset_index(drop=True)
    cases = []
    items = []
    parsed = []
    for i, r in enumerate(rows.itertuples(index=False)):
        sid = str(r.uid)
        k = 4 if i < 4 else 5
        ensure(0 <= r.role < k, "原始職業索引有異")
        items.append(Item(sid, sid, None, 0, None, k))
        parsed.append(options_only(opts[:k]))
        cases.append(
            dict(
                subject_id=sid,
                datetime=asdate(r.date).isoformat(),
                gender={0: "", 1: "male", 2: "female"}[r.sex],
            )
        )
    marks = []
    f = project_all(items, parsed, cases, marks.append)
    ensure(
        len(marks) == 1
        and all(v == "完整投影" for v in f.reasons)
        and not f.exact.any(),
        "未完成日級轉移",
    )
    r = panel(
        f, np.arange(len(items)), rows.role.to_numpy(int), shifts(rows.uid), pooled=True
    )
    ensure(
        len(r["models"]) == len(PLAN["models"]) - 1 and len(dump(r)) > 0,
        "多類報告格式不完整",
    )
    ensure(
        all(
            r["models"][k]["identical"]
            for k in PLAN["models"]
            if k.startswith("Exact-")
        ),
        "缺鐘點誤用精確模型",
    )
    print("匿名職業、混合選項數、退回先驗及逐人負控制通過", f.p.shape, flush=True)
    for name in ("annual", "wikidata", "cura"):
        if name == "cura" and not local_custody():
            continue
        r = load(name).iloc[0]
        day = asdate(int(r.date))
        c = dict(
            datetime=day.isoformat(), gender={0: "", 1: "male", 2: "female"}[r.sex]
        )
        if name == "cura":
            # 原表固定時差，依原始 UTC 加固定時差回到原鐘面，不推測歷史地區規則。
            t = datetime.fromtimestamp(int(r.ts) + int(r.offset) * 60, UTC).replace(
                tzinfo=None
            )
            ensure(r.offset in (0, 60), "原表時制有異")
            c.update(
                source_clock=t.isoformat(),
                zone="Etc/GMT-1" if r.offset else "Etc/UTC",
                latitude=r.lat,
                longitude=r.lon,
            )
        person = subject(c)
        if name == "cura":
            ensure(
                len(person.clocks) == S and person.clocks[0]["ts"] == r.ts,
                "真鐘點對位失敗",
            )
        key = (
            str(r.uid),
            "occupation" if name == "cura" else name,
            int(r.event_year) if name == "annual" else 0,
        )
        out = estimate({key[0]: person}, {key})
        ensure(out[key].shape[:2] == (len(PLAN["models"]), S), "位移形狀不符")
        print(name, "轉移介面通過", flush=True)


if __name__ == "__main__":
    audit()
