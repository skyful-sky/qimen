"""開放分區時間等距抽查。只向排盤引擎提供已觀測瞬間，不讀事件結果。"""

from collections import Counter
from datetime import UTC, datetime, timedelta

from qimen_lab.calendar import ChartClock
from qimen_lab.data.splits import ROOT, load
from qimen_lab.dynamic.clocks import general, moment
from qimen_lab.dynamic.plates import PALACE, RING, daily, layout, rotate
from qimen_lab.liuren import month_general
from qimen_lab.natal.almanac import CYCLE
from qimen_lab.qimen import hour_chart, load_kin
from qimen_lab.research.execution import save


def compare(c):
    t = moment(c.utc, 480)
    k = load_kin(ROOT)
    a = k.Qimen(*c.local.timetuple()[:5])
    x = a.gpan()
    stars, doors = daily(t.term < 12, t.day)
    yield "day_stars", all(x["星"][PALACE[i + 1]] == v for i, v in enumerate(stars))
    yield (
        "day_doors",
        all(x["門"][PALACE[p]] == v for p, v in zip(RING, doors, strict=True)),
    )
    z = k.config.gangzhi(*c.local.timetuple()[:5])
    yield "pillars", z[2:] == [CYCLE[t.day], CYCLE[t.hour], CYCLE[t.minute]]
    for jie in (True, False):
        name = "jieqi" if jie else "zhongqi"
        yield "liuren_" + name, month_general(c, name) == general(t.term, jie)
    for m in ("chaibu", "zhirun", "minute"):
        sign, ju, _, idx = layout(t, m)
        plate = rotate(sign, ju, idx)
        if m == "minute":
            x = a.pan_minute(1)
            yield (
                "minute_ju",
                x["排局"][:3]
                == ("陽" if sign == 1 else "陰") + "遁" + "一二三四五六七八九"[ju - 1],
            )
            yield (
                "minute_earth",
                all(x["地盤"].get(PALACE[p]) == plate.earth[p] for p in range(1, 10)),
            )
            yield (
                "minute_doors",
                all(
                    x["門"].get(PALACE[p]) == v
                    for p, v in zip(RING, plate.door, strict=True)
                ),
            )
            yield (
                "minute_stars",
                all(
                    x["星"].get(PALACE[p]) == ("禽" if v == "芮" else v)
                    for p, v in zip(RING, plate.star, strict=True)
                ),
            )
            continue
        y = hour_chart(c, ROOT, m)
        yield m + "_ju", y["ju"] == ju and y["dun"] == ("陽遁" if sign == 1 else "陰遁")
        yield (
            m + "_plates",
            all(
                (p["earth_stem"], p["sky_stem"], p["star"][1], p["gate"][0], p["god"])
                == (
                    plate.earth[at],
                    plate.sky[i],
                    plate.star[i],
                    plate.door[i],
                    plate.god[i],
                )
                for i, at in enumerate(RING)
                for p in [y["palaces"][at - 1]]
            ),
        )


def audit():
    times = load("quake").ts.to_numpy()[::53]
    total = Counter()
    correct = Counter()
    for ts in times:
        utc = datetime.fromtimestamp(int(ts), UTC)
        local = (utc + timedelta(hours=8)).replace(tzinfo=None)
        c = ChartClock(utc, local, utc + timedelta(hours=8), "standard")
        for name, same in compare(c):
            total[name] += 1
            correct[name] += int(same)
    return dict(
        design="開放區 USGS 時刻依序每 53 筆抽一，轉換成東八區供異源引擎核對。",
        n=len(times),
        matched=dict(correct),
        denominators=dict(total),
    )


if __name__ == "__main__":
    result = audit()
    print(result)
    save(ROOT / "reports/dynamic/engine_audit.json", result)
