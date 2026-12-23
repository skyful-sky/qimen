"""僅使用上游非標籤排盤資料，比較已指定的鐘點，不從選項補推時辰。"""
import json
from datetime import datetime
from pathlib import Path
from tyme4py.solar import SolarTime
from qimen_lab.calendar import pillars
from qimen_lab.sources import obtain, read_manifest

ROOT = Path(__file__).resolve().parents[1]
KEYS = ("year", "month", "day", "hour")


def audit():
    count = {n: {"matched": 0, "total": 0} for n in ("baziqa", "tyme", "fate", "stated")}
    errors = []

    def check(name, expected, actual, year, index):
        row = count[name]
        row["total"] += 1
        row["matched"] += int(expected == actual)
        if expected != actual:
            errors.append({"source": name, "edition_year": year, "index": index,
                           "columns": [k for k, a, b in zip(KEYS[:len(expected)], expected, actual, strict=True) if a != b]})

    for spec in read_manifest(ROOT):
        if spec["repo"] == "ChenJiangxi/BaziQA" and spec["path"].startswith("charts/bazi/"):
            f = obtain(ROOT, spec, offline=True)
            for i, row in enumerate(json.loads(f.read_bytes())["charts"].values()):
                chart = row["chart"]
                t = datetime.fromisoformat(chart["datetime"])
                fields = KEYS if chart["pillars"]["hour"] else KEYS[:3]
                ref = tuple(chart["pillars"][k]["ganzhi"] for k in fields)
                if len(ref) == 3:
                    assert f.stem == "hkjfma_2013" and row["case_no"] == "4"
                year = int(f.stem[-4:])
                check("baziqa", ref, pillars(t, "zi_start")[:len(ref)], year, i)
                other = SolarTime.from_ymd_hms(*t.timetuple()[:6]).get_lunar_hour().get_eight_char()
                check("tyme", ref, tuple(str(other).split())[:len(ref)], year, i)
        elif spec["repo"] == "shunshi-ai/fate-bench" and spec["path"] == "data/cases.json":
            for i, row in enumerate(json.loads(obtain(ROOT, spec, offline=True).read_bytes())):
                if not (row.get("charts") or {}).get("bazi"):
                    continue
                birth, time = row["birth_info"], row["resolved_time"]
                t = datetime(birth["year"], birth["month"], birth["day"], time["hour"], time["minute"])
                ref = tuple(row["charts"]["bazi"]["pillars"][k] for k in KEYS)
                actual = pillars(t, "midnight")
                check("fate", ref, actual, row["year"], i)
                if stated := birth.get("pillars_stated_by_master"):
                    check("stated", tuple(x[:2] for x in stated.split()), actual, row["year"], i)
    assert [n["total"] for n in count.values()] == [117, 117, 69, 3], "來源分母改變"
    return {"metrics": count, "full_baziqa": 116, "partial_baziqa": 1, "differences": errors}


if __name__ == "__main__":
    results = audit()
    text = json.dumps(results, ensure_ascii=False, indent=2)
    (ROOT / "reports/pillars.json").write_text(text + "\n", encoding="utf8", newline="\n")
    print(text)
    raise SystemExit(int(bool(results["differences"])))
