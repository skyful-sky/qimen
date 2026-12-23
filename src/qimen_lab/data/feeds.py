"""公開原始檔只在忽略區暫存。此處只做來源與欄位檢查，不輸出個案。"""

import time
from .common import CONFIG, archive, download

HF_SHA = "7a15ef6c678d67d1a923187a57444deb3fa5a8b6"
HF_URL = f"https://huggingface.co/datasets/shunshi-ai/east-asian-celebrity-bazi/resolve/{HF_SHA}/east_asian_celebrity_bazi.csv"


def sources(name):
    if name == "cura":
        for i in range(1, 7):
            yield f"cura/A{i}.html", f"http://cura.free.fr/gauq/902gdA{i}.html", {}
    elif name == "football":
        for year in range(CONFIG["football"]["start"], CONFIG["football"]["end"] + 1):
            season = f"{year % 100:02d}{(year + 1) % 100:02d}"
            for league in CONFIG["football"]["divisions"]:
                yield (
                    f"football/{season}_{league}.csv",
                    f"https://www.football-data.co.uk/mmz4281/{season}/{league}.csv",
                    {},
                )
    elif name == "quake":
        for start in range(1990, 2026, 3):
            url = (
                "https://earthquake.usgs.gov/fdsnws/event/1/query?format=csv&orderby=time-asc"
                f"&starttime={start}-01-01&endtime={start + 3}-01-01&minmagnitude=5.5&eventtype=earthquake"
            )
            yield f"quake/{start}.csv", url, {}
    elif name == "east_asian":
        yield "east_asian/data.csv", HF_URL, {}
    elif name == "venues":
        yield (
            "venues/stadmap1",
            "https://raw.githubusercontent.com/f-a24/england-football-map/b0fa49ea39a51f41f57907dc761397c58eae1367/src/data/clubs.json",
            {},
        )
        yield (
            "venues/footmap",
            "https://raw.githubusercontent.com/joepavitt/footballmap/192079adb6432f120a7cb24ca87c2c5b2f3b5f34/stadiums.csv",
            {},
        )
    elif name == "fomc":
        yield (
            "fomc/meetings.html",
            "https://www.federalreserve.gov/monetarypolicy/fomccalendars.htm",
            {},
        )
        yield (
            "fomc/close.csv",
            "https://fred.stlouisfed.org/graph/fredgraph.csv?id=SP500",
            {},
        )
    else:
        raise ValueError("未知來源")


def fetch(name, offline=False):
    blobs = {}
    for key, url, options in sources(name):
        data = download(key, url, offline, **options)
        if len(data) < 2000 or (key.endswith(".csv") and b"," not in data[:256]):
            raise ValueError("格式錯誤 " + key)
        blobs[url] = data
        print(key, len(data), flush=True)
        if not offline:
            time.sleep(0.5)
    archive(name, blobs)


if __name__ == "__main__":
    from concurrent.futures import ThreadPoolExecutor

    with ThreadPoolExecutor(3) as pool:
        jobs = {
            k: pool.submit(fetch, k)
            for k in ("cura", "football", "quake", "east_asian", "fomc")
        }
        for name, job in jobs.items():
            if err := job.exception():
                print(name, type(err).__name__, str(err)[:160])
