"""紫微排盤。僅輸出結構化盤面，不包含生成式解讀。"""
import json
import subprocess
from datetime import date
from pathlib import Path
from functools import lru_cache
from x_iztro import Astro
from qimen_lab.sources import check_engine


def _validate(day, hour, gender, maximum=12):
    if (type(day) is not date or type(hour) is not int or not 0 <= hour <= maximum
            or gender not in ("male", "female")):
        raise ValueError("無效的日期、時辰索引或性別")


@lru_cache(maxsize=1)
def _astro():
    return Astro()


def sanhe(day: date, hour: int, gender: str, *, fix_leap: bool = True) -> dict:
    _validate(day, hour, gender)
    chart = _astro().by_solar(day.isoformat(), hour, gender, fix_leap=fix_leap, language="zh-TW")
    pals, muts = {}, {}
    for p in chart.palaces:
        stars = (*p.major_stars, *p.minor_stars, *p.adjective_stars)
        muts.update({s.name: s.mutagen for s in stars if s.mutagen})
        pals[p.earthly_branch] = {
            "name": p.name, "stem": p.heavenly_stem, "stars": [s.name for s in stars],
            "major": [s.name for s in p.major_stars], "is_body": p.is_body_palace,
            "changsheng": p.changsheng12, "boshi": p.boshi12, "ages": tuple(p.decadal.range)
        }
    return {"soul": chart.soul, "body": chart.body, "class": chart.five_elements_class,
            "life": chart.earthly_branch_of_soul_palace, "body_palace": chart.earthly_branch_of_body_palace,
            "mutagens": muts, "palaces": pals}


def tianji(rows: list[tuple[date, int, str]], root: Path, *, leap: str = "split") -> list[dict]:
    if leap not in ("split", "next-month", "prev-month", "origin-month"):
        raise ValueError("不支援此閏月規則")
    requests = []
    for d, hour, gender in rows:
        _validate(d, hour, gender, maximum=11)
        requests.append([d.year, d.month, d.day, hour, gender])
    check_engine(root, "ziwei-doushu")
    p = subprocess.run(["node", "--conditions=react-server", "--import", "tsx", "scripts/tianji.ts"],
                       cwd=root, input=json.dumps([leap, requests]), text=True, encoding="utf8",
                       capture_output=True, check=True, timeout=max(60, len(rows)))
    charts = json.loads(p.stdout)
    if len(charts) != len(requests):
        raise ValueError("回傳盤數不符")
    return charts
