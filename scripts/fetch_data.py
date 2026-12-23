"""依來源清單重建工作區。競賽來源只供獨立封裝步驟使用。"""

import argparse
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from qimen_lab.sources import obtain, read_manifest
from qimen_lab.references import location_asset

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline", action="store_true", help="僅驗證已下載的快取")
    parser.add_argument("--contest", action="store_true", help="於封裝前下載競賽來源")
    parser.add_argument(
        "--discovery", nargs="*", help="重建或核驗發現區來源，可指定若干來源代碼"
    )
    args = parser.parse_args()
    if args.discovery is not None:
        from qimen_lab.data.reproduce import fetch
        from qimen_lab.data.splits import NAMES

        if args.contest:
            parser.error("不可在同一次擷取中合併兩個分區")
        fetch(args.discovery or (*NAMES, "metaculus"), args.offline)
        return
    state = json.loads((ROOT / "state/PROJECT_STATE.json").read_bytes())
    if args.contest and (state["stage"] != "Stage 0" or state["vault_materialized"]):
        parser.error("封存後禁止重建競賽來源")
    rows = [
        r
        for r in read_manifest(ROOT)
        if args.contest
        or r["repo"] not in {"ChenJiangxi/BaziQA", "shunshi-ai/fate-bench"}
    ]
    with ThreadPoolExecutor(4) as pool:
        paths = list(pool.map(lambda s: obtain(ROOT, s, args.offline), rows))
    location_asset(ROOT, args.offline)
    from qimen_lab.natal.sources import extra

    extra(ROOT, args.offline)
    if args.contest:
        from qimen_lab.organizer import organizer_snapshot, check_posts

        print(
            "官方屆別", len(check_posts(organizer_snapshot(ROOT, offline=args.offline)))
        )
    print(f"校驗通過 {len(paths)} 檔，共 {sum(p.stat().st_size for p in paths)} 位元組")


if __name__ == "__main__":
    main()
