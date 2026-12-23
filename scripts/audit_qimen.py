"""G0-Q1，2024 年廿四節氣前後各十五分鐘，逐局記錄相異的定局。"""

from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
import json
from lunar_python import Solar

from qimen_lab.qimen import ju_kin, load_bazaar
from qimen_lab.liuren import TRAD

ROOT = Path(__file__).resolve().parents[1]


def main():
    table = Solar.fromYmd(2024, 6, 1).getLunar().getJieQiTable()
    events = [
        (
            name.translate(TRAD) if name != "DONG_ZHI" else "冬至",
            datetime.fromisoformat(stamp.toYmdHms()),
        )
        for name, stamp in table.items()
        if stamp.getYear() == 2024
    ]
    assert len(set(t for t, _ in events)) == 24
    bazaar = load_bazaar(ROOT)
    report = {}
    for method in ("chaibu", "zhirun"):
        changes = Counter()
        differences = []
        matched = 0
        for i, (term, stamp) in enumerate(events):
            for delta in (-15, 15):
                t = (stamp + timedelta(minutes=delta)).replace(second=0)
                active = events[i - 1][0] if delta < 0 else term
                kin = ju_kin(t, ROOT, method)
                other = bazaar.cast_hour(t, 8, method)
                comp = other["dun"], other["ju"], other["term"]
                if kin[:2] == comp[:2]:
                    matched += 1
                if kin[0] != comp[0]:
                    changes["遁別"] += 1
                if kin[1] != comp[1]:
                    changes["局數"] += 1
                if kin[2] != active:
                    changes["kin節氣"] += 1
                if comp[2] != active:
                    changes["bazaar定局所用節氣"] += 1
                if kin != comp or kin[2] != active:
                    differences.append(
                        {
                            "at": t.isoformat(),
                            "term": term,
                            "delta": delta,
                            "active": active,
                            "kin": kin,
                            "bazaar": comp,
                        }
                    )
        report[method] = dict(
            total=len(events) * 2, matched=matched, changes=changes, details=differences
        )
        print(method, matched, changes, flush=True)
    (ROOT / "reports/qimen.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
