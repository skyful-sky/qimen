"""於發現集、鎖定節令及規則表做介面差分。只公布總數。"""

import json
import sqlite3
from collections import Counter
from datetime import datetime, time, timedelta

from qimen_lab.calendar import luck_cycles, pillars
from qimen_lab.data.splits import ROOT, load
from qimen_lab.natal.almanac import luck_pillar, mingyu_keys, month, solar, terms
from qimen_lab.natal.bazi import facts
from qimen_lab.natal.catalog import catalog, pattern_records
from qimen_lab.natal.moments import asdate, births
from qimen_lab.natal.native import cache_file, values
from qimen_lab.natal.qimen_features import facts as qm
from qimen_lab.natal.ziwei_features import mainstream, tianji


def run():
    totals = Counter()
    rows = list(births(load("cura")))
    totals["clocks"] = len(rows)
    sample = rows[::41] + [r for r in rows if r.clock().local.hour == 23][::7]
    catalog_ = catalog()
    all_m, all_t = set(), set()
    for b in sample:
        for mode in ("standard", "apparent", "zi", "boundary", "leap"):
            all_m.update(mingyu_keys(b, mode))
            all_t.update(b.tianji_keys(mode))
    native = values("mingyu", all_m)
    charts = values("tianji", all_t)
    for b in sample:
        for mode in ("standard", "apparent", "zi", "boundary", "leap"):
            for (clock, _, _, _), m, t in zip(
                b.grid(mode),
                list(mingyu_keys(b, mode))[::2],
                list(b.tianji_keys(mode))[::2],
                strict=True,
            ):
                totals["birth_rollover"] += 1
                rollover = "zi_start" if mode == "zi" else "midnight"
                totals["birth_equal"] += int(m[0] == clock.pillars(rollover))
                f = {
                    **facts(m, native[m], timed=True),
                    **mainstream(t, 0),
                    **tianji(charts[t]),
                    **qm(clock),
                }
                catalog_.vector(f)
                totals["interfaces"] += 1
    for year in (1817, 1880, 1900, 1960, 2000, 2024):
        for t in terms(year)[0][2:]:
            for sec in (-1, 0, 1):
                check = t + timedelta(seconds=sec)
                e = solar(check).getLunar()
                a = (*pillars(check)[:2], e.getPrevJieQi().getName())
                totals["solar_terms"] += 1
                totals["solar_equal"] += int(a == month(check))
    for b in list(births(load("annual")))[::349]:
        for gender in b.genders:
            for h in (0, 6, 11):
                t = datetime.combine(asdate(b.day), time(h * 2))
                ref = luck_cycles(t, "male" if gender == 1 else "female")
                g = next(r["pillar"] for r in ref if r["start"] <= b.year <= r["end"])
                totals["luck"] += 1
                totals["luck_equal"] += int(g == luck_pillar(b.day, h, gender, b.year))
    if any(
        totals[k] != totals[j]
        for k, j in (
            ("birth_rollover", "birth_equal"),
            ("solar_terms", "solar_equal"),
            ("luck", "luck_equal"),
        )
    ):
        raise ValueError(dict(totals))
    for which in ("mingyu", "tianji"):
        with sqlite3.connect(f"file:{cache_file(which)}?mode=ro", uri=True) as db:
            seen = [set(), set(), set()]
            for (v,) in db.execute("select v from charts"):
                totals[which] += 1
                for i, names in enumerate(json.loads(v)):
                    seen[i].update(names)
            if which == "mingyu":
                totals.update(
                    observed_natal=len(seen[0]),
                    observed_year=len(seen[1]),
                    observed_climate=len(seen[2]),
                )
            else:
                totals.update(
                    observed_patterns=len(seen[0]), observed_notes=len(seen[1])
                )
                if seen[0] != {n for family, n in catalog_.index if family == "TJ"}:
                    raise ValueError("格局名錄有遺漏")
    return {
        "audit": dict(totals),
        "predicates": len(catalog_.rules),
        "family": catalog_.count,
        "unreachable": [
            n
            for n, files in pattern_records().items()
            if all(flag == "unreachable" for _, flag in files)
        ],
    }


if __name__ == "__main__":
    result = run()
    print(result)
    (ROOT / "reports/natal_keys.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
