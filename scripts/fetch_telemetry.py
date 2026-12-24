"""重建無事件標籤的環境索引。只查公開主場清單、GFZ 與 Open-Meteo。"""

import argparse
import hashlib
import json
import time
from datetime import UTC, date, datetime

import numpy as np
import pandas as pd

from qimen_lab.data.common import ROOT, get_bytes, stable_bytes, store
from qimen_lab.data.dynamic import OLDER, venues
from qimen_lab.data.splits import encode

KURL = "https://kp.gfz.de/app/files/Kp_ap_Ap_SN_F107_since_1932.txt"
WURL = "https://archive-api.open-meteo.com/v1/archive"
CACHE = ROOT / "data/raw/telemetry"
LOCK = ROOT / "configs/telemetry.lock.json"
OUT = ROOT / "data/telemetry"
FIELDS = ["pressure_msl", "wind_speed_10m", "precipitation"]
WSTART, WEND = "2019-07-30", "2026-06-30"
KSTART, KEND = "1989-12-29", "2026-07-31"


def digest(x):
    return hashlib.sha256(x).hexdigest()


def grounds():
    recent, old = venues()
    return sorted(
        set(recent.values())
        | {
            old[k]
            for k in (
                *OLDER.values(),
                "Everton",
                "Brentford",
                "AFC Wimbledon",
                "York City",
            )
        }
    )


def fetch(key, url, params, offline, cost=0):
    p = CACHE / key
    if not p.exists() and not offline:
        if cost:
            # 保守限流，所有快取不再請求。按變數、時長和地點計算。
            usage = CACHE / "usage.jsonl"
            while True:
                now = time.time()
                recent = (
                    [json.loads(line) for line in usage.read_text().splitlines()]
                    if usage.exists()
                    else []
                )
                delays = []
                for sec, limit in ((60, 480), (3600, 4700), (86400, 9300)):
                    active = [(s, w) for s, w in recent if s > now - sec]
                    if cost + sum(w for s, w in active) > limit:
                        delays.append(sec + 1 - now + min(s for s, w in active))
                if not delays:
                    break
                print("依免費額度暫緩", round(max(delays)), "秒", flush=True)
                time.sleep(max(delays))
            with usage.open("a") as f:
                f.write(json.dumps([now, cost]) + "\n")
        blob = get_bytes(url, params=params, timeout=150, attempts=1)
        store(p, blob)
    return p.read_bytes()


def request(points, end, key, offline):
    args = dict(
        latitude=",".join(str(a) for a, b in points),
        longitude=",".join(str(b) for a, b in points),
        cell_selection="land",
        elevation=",".join(["nan"] * len(points)),
        hourly=",".join(FIELDS),
        timezone="UTC",
        wind_speed_unit="ms",
        models="era5",
        start_date=WSTART,
        end_date=end,
        timeformat="unixtime",
    )
    cost = len(points) * max(
        1,
        np.ceil(
            (1 + (date.fromisoformat(end) - date.fromisoformat(WSTART)).days) * 3 / 140
        ),
    )
    raw = fetch(key, WURL, args, offline, float(cost))
    result = json.loads(raw)
    if isinstance(result, dict):
        result = [result]
    if len(points) != len(result):
        raise ValueError("格點數不符")
    for row in result:
        if (
            row["hourly_units"]
            != dict(
                time="unixtime",
                pressure_msl="hPa",
                wind_speed_10m="m/s",
                precipitation="mm",
            )
            or row["utc_offset_seconds"] != 0
        ):
            raise ValueError("單位或時區不符")
        row.pop("generationtime_ms", None)
    return result, dict(params=args, sha256=digest(stable_bytes(result)))


def grid(r):
    return r["latitude"], r["longitude"]


def weather(points, offline):
    records = {}
    lookup = {}
    for start in range(0, len(points), 12):
        batch = points[start : start + 12]
        key = f"grid_{start}.json"
        rows, records[key] = request(batch, WSTART, key, offline)
        for (a, b), r in zip(batch, rows, strict=True):
            p = grid(r)
            if abs(p[0] - a) > 0.5 or abs(p[1] - b) > 0.5:
                raise ValueError("回傳位置與場地不符")
            lookup.setdefault(p, []).append([a, b])
    print("場地", len(points), "相異格點", len(lookup), flush=True)
    fields = {}
    locations = []
    times = (
        pd.date_range(WSTART, WEND, freq="h", tz="UTC", inclusive="left")
        .union(pd.date_range(WEND, periods=24, freq="h", tz="UTC"))
        .as_unit("s")
        .astype("int64")
        .to_numpy()
    )
    for i, (cell, stations) in enumerate(sorted(lookup.items())):
        key = f"era5_{i:03d}.json"
        rows, records[key] = request([stations[0]], WEND, key, offline)
        if grid(rows[0]) != cell:
            raise ValueError("同一座標格點改變")
        f = pd.DataFrame(rows[0]["hourly"])
        if not np.array_equal(f.time, times):
            raise ValueError("逐時資料缺漏")
        w = indicators(f)
        fields[str(i)] = w
        locations.append(
            dict(grid=cell, grounds=stations, missing=int((w == 255).sum()))
        )
        print("格點", i + 1, "時段", len(w), flush=True)
    return pd.DataFrame(fields), dict(
        requests=records,
        locations=locations,
        utc_start=int(times[0]),
        utc_end=int(times[-1]),
        hours=len(times),
        url=WURL,
    )


def indicators(f):
    # 轉成十分位整數避免二進位浮點數令臨界值翻轉。
    p, v, r = [np.rint(f[k].to_numpy(float) * 10) for k in FIELDS]
    ok = np.isfinite(p + np.roll(p, 3) + v + np.roll(v, 1) + r)
    ok[:3] = False
    dp = p - np.roll(p, 3)
    dv = v - np.roll(v, 1)
    flags = sum(
        (x.astype(np.uint8) << j)
        for j, x in enumerate((dp <= -40, dp >= 40, dv >= 50, v >= 100, r >= 20))
    )
    return np.where(ok, flags, np.uint8(255))


def space(offline):
    raw = fetch("Kp", KURL, None, offline)
    start, end = map(date.fromisoformat, (KSTART, KEND))
    days = []
    values = []
    for line in raw.splitlines():
        if line.startswith(b"#"):
            continue
        a = line.split()
        day = date(*map(int, a[:3]))
        if start <= day <= end:
            if int(a[-1]) < 1:
                raise ValueError("期間尚未發布正式 Kp")
            days.append(day)
            values.extend(map(float, a[7:15]))
    if list(pd.date_range(start, end).date) != days:
        raise ValueError("地磁時間不連續")
    kp = np.array(values)
    if (
        (kp < 0).any()
        or (kp > 9).any()
        or not np.allclose(kp * 3, np.round(kp * 3), atol=0.00101)
    ):
        raise ValueError("Kp 異常")
    data = np.round(kp * 3).astype("uint8")
    return pd.DataFrame({"kp_thirds": data}), dict(
        url=KURL,
        utc_start=int(datetime.fromisoformat(KSTART).replace(tzinfo=UTC).timestamp()),
        end=KEND,
        periods=len(kp),
        sha256=digest(data.tobytes()),
    )


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true")
    args = parser.parse_args()
    CACHE.mkdir(exist_ok=True, parents=True)
    out = {}
    original = json.loads(LOCK.read_bytes()) if LOCK.exists() else None
    kp, out["kp"] = space(args.offline)
    points = (
        grounds()
        if not original
        else sorted(
            tuple(p) for r in original["weather"]["locations"] for p in r["grounds"]
        )
    )
    ww, out["weather"] = weather(points, args.offline)
    tables = {"weather": encode(ww), "kp": encode(kp)}
    for name, blob in tables.items():
        out[name]["table_sha256"] = digest(blob)
    if original:
        if stable_bytes(original) != stable_bytes(out):
            raise ValueError("來源或索引已變更，不可覆寫")
    else:
        store(LOCK, (json.dumps(out, indent=2, ensure_ascii=False) + "\n").encode())
    for name, blob in tables.items():
        store(OUT / (name + ".parquet"), blob)
    print("完成逐時氣象與三小時地磁索引", len(ww), len(kp))


if __name__ == "__main__":
    main()
