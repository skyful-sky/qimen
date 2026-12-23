"""登記 G0-Z1。以獨立星曜演算對照 x-iztro，逐盤計算，不抽除差異。"""
import sys
from collections import Counter
from datetime import date
from pathlib import Path
import json
from qimen_lab.ziwei import sanhe
from qimen_lab.sources import check_engine

ROOT = Path(__file__).resolve().parents[1]
STARS = set(("紫微 天機 太陽 武曲 天同 廉貞 天府 太陰 貪狼 巨門 天相 天梁 七殺 破軍 "
             "文昌 文曲 左輔 右弼 祿存 擎羊 陀羅 天魁 天鉞 火星 鈴星 地空 地劫 天馬 "
             "紅鸞 天喜 龍池 鳳閣 天哭 天虛 天刑 天姚 天才 天壽 孤辰 寡宿").split())


def compare(chart, ref, luck):
    errors = set()
    if (chart["soul"], chart["body"], chart["class"]) != (
            ref["soul"], ref["body"], ref["five_elements_class"]):
        errors.add("命身局")
    ages = {d["branch"]: tuple(d["ages"]) for d in luck["daxian"]}
    present = set()
    for p in ref["palaces"]:
        branch = p["branch"]
        actual = chart["palaces"][branch]
        for k in ("changsheng", "boshi"):
            if p[k] != actual[k]:
                errors.add(k)
        if ages[branch] != actual["ages"]:
            errors.add("大限")
        expected = STARS.intersection(p["stars"])
        present.update(expected)
        errors |= expected ^ STARS.intersection(actual["stars"])
    errors |= STARS - present
    return errors


def main():
    sys.path.insert(0, str(check_engine(ROOT, "bazaar-of-fates")))
    from fortune import ziwei_ext
    from fortune.lunar import to_solar
    metrics = Counter()
    total = matched = 0
    examples = []
    for year in range(1924, 1984):
        for month in range(1, 13):
            when = to_solar(year, month, 15)
            for hour in range(12):
                for male in [True, False]:
                    total += 1
                    natal = ziwei_ext.build_chart_lunar(year, month, 15, hour)
                    luck = ziwei_ext.luck(natal, male, date(2026, 1, 1))
                    c = sanhe(when, hour, "male" if male else "female")
                    errors = compare(c, natal, luck)
                    if errors:
                        metrics.update(sorted(errors))
                        if len(examples) < 8:
                            examples.append([str(when), hour, male, sorted(errors)])
                    else:
                        matched += 1
        if year % 10 == 3:
            print(year, matched, total, dict(metrics), flush=True)
    assert total == 17280
    result = {"matched": matched, "total": total, "stars": len(STARS),
              "discrepancies": dict(metrics), "examples": examples}
    (ROOT / "reports/ziwei.json").write_text(json.dumps(result, ensure_ascii=False, indent=2)
                                            + "\n", encoding="utf8", newline="\n")
    return int(matched != total)


if __name__ == "__main__":
    raise SystemExit(main())
