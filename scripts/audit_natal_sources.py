"""不見標籤地核對講義與兩個規則引擎，輸出摘要。"""

import json
from datetime import datetime
from pathlib import Path

from qimen_lab.calendar import GAN, ZHI, pillars
from qimen_lab.data.splits import ROOT, load
from qimen_lab.natal.moments import births, is_leap
from qimen_lab.natal.native import bridge, extra
from qimen_lab.natal.notes import extract


def run():
    notes = extract(ROOT)
    if notes != json.loads((ROOT / "configs/tianji_conditions.json").read_bytes()):
        raise ValueError("講義選取與版本不一致")
    p = extra(ROOT)
    rules = json.loads((p / "climate-rules.json").read_bytes())
    details = json.loads((p / "climate-details.json").read_bytes())
    full = [r for r in rules if r["id"] in details]
    days = sorted(set(map(int, load("wikidata").date)))
    # 依日期選取，不按任何結果篩選。
    samples = {False: [], True: []}
    for day in days[::3]:
        samples[is_leap(day)].append(day)
        if min(map(len, samples.values())) >= 16:
            break
    keys = [
        (d, h, s, policy)
        for leap, dd in samples.items()
        for d in dd[:16]
        for h in range(12)
        for s in (1, 2)
        for policy in (("split", "origin-month") if leap else ("split",))
    ]
    sample = list(births(load("cura")))[::37][:256]
    keys.extend(next(r.tianji_keys()) for r in sample)
    memo = bridge("tianji", keys)
    vanilla = bridge("tianji", keys, native=True)
    match = sum(a == b for a, b in zip(memo, vanilla, strict=True))
    if match != len(keys):
        raise ValueError("記憶化排盤出現差異")

    def row(b):
        year = b.year
        t = datetime.strptime(str(b.day), "%Y%m%d").replace(hour=12)
        annual = GAN[(year - 4) % 10] + ZHI[(year - 4) % 12]
        return pillars(t), "", b.genders[0], annual

    times = [row(b) for b in list(births(load("annual")))[::251][:256]]
    info = bridge("mingyu", times)
    if any(
        not set(a).issubset(info["names"])
        or not set(b).issubset(info["annual"])
        or any(x >= len(full) for x in c)
        for a, b, c in info["data"]
    ):
        raise ValueError("星煞名或條件 ID 不符")
    return {
        "confirmed": notes["confirmed"],
        "quoted_segments": notes["quoted_segments"],
        "matched": notes["distinct_pairs"],
        "retained": len(notes["conditions"]),
        "patterns_checked": len(keys),
        "identical": match,
        "exact_clocks": len(sample),
        "leap_clocks": sum(k[-1] == "origin-month" for k in keys),
        "climate_total": len(rules),
        "climate_complete": len(full),
        "shensha_natal": len(info["names"]),
        "shensha_annual": len(info["annual"]),
        "annual_probes": len(times),
        "shensha_observed": len({n for a, _, _ in info["data"] for n in a}),
        "flow_observed": len({n for _, b, _ in info["data"] for n in b}),
    }


if __name__ == "__main__":
    obj = run()
    print(json.dumps(obj, ensure_ascii=False))
    Path("reports/natal_sources.json").write_text(
        json.dumps(obj, ensure_ascii=False, indent=2) + "\n"
    )
