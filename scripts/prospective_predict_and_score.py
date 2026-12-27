"""前瞻批次入口。只處理新公開資料，無手動回填時間、輸入結果或改動模型的選項。"""

from __future__ import annotations

import argparse
import fcntl
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from time import monotonic

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from qimen_lab.prospective.board import metrics, render
from qimen_lab.prospective.core import PLAN, ROOT, preflight, require, stamp
from qimen_lab.prospective.ledger import BOARD, load
from qimen_lab.prospective.sources import collect, evaluate


def checked(folder, gate):
    book = load(folder, gate)
    p = folder / BOARD
    require(p.resolve() == p, "榜單路徑不符")
    if book.batches:
        require(p.read_text() == render(book), "榜單與原鏈不符")
    else:
        require(not p.exists(), "批次缺失")
    return book


def save(folder, raw, book):
    sub = folder / "prospective"
    sub.mkdir(exist_ok=True, parents=True)
    dest = sub / book.batches[-1]["name"]
    # 先備妥兩份檔案，透過硬連結排他發表新批次，不容許覆寫。
    tmp = folder / ".score.tmp"
    tmp_batch = folder / ".batch.tmp"
    require(not tmp.exists() and not tmp_batch.exists(), "須先核查中斷的寫入")
    try:
        for path, body in [(tmp, render(book).encode()), (tmp_batch, raw)]:
            with path.open("xb") as stream:
                stream.write(body)
                stream.flush()
                os.fsync(stream.fileno())
        os.link(tmp_batch, dest)
        os.replace(tmp, folder / BOARD)
    finally:
        tmp.unlink(missing_ok=True)
        tmp_batch.unlink(missing_ok=True)


def execute(mode):
    clock = monotonic()
    gate = preflight()
    folder = ROOT / "predictions"
    book = checked(folder, gate)
    report = {"模式": mode, "原批數": len(book.batches), "寫入": False}
    if mode != "verify":
        pending = book.pending()
        data, proof = collect(pending)
        now = datetime.now(UTC).replace(microsecond=0)
        new, resolved, hk = evaluate(data, now, pending)
        proof.update(hkjfma=hk, eligible={k: len(v) for k, v in new.items()})
        report.update(
            取樣時間=stamp(now),
            可用候選=proof["eligible"],
            主辦方=hk,
            來源={
                k: [z.get("http", z.get("error")), z.get("count")]
                for k, z in proof["sources"].items()
            },
        )
        require(set(data) & set(PLAN["limits"]) or resolved, "所有報價來源均無法使用")
        batch = book.prepare(new, resolved, now, proof)
        if batch:
            raw, book = batch
            report["本批"] = book.batches[-1]
            require(monotonic() - clock < 55, "批次過時，停止發布")
            if mode == "write":
                save(folder, raw, book)
                book = checked(folder, gate)
                report["寫入"] = True
            else:
                render(book)
        else:
            report["本批"] = None
    report.update(
        鏈尾=book.tip,
        批數=len(book.batches),
        統計={k: metrics(book, k) for k in PLAN["limits"]},
        耗秒=round(monotonic() - clock, 3),
    )
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    args = parser.add_mutually_exclusive_group(required=True)
    for k, help_text in [
        ("dry-run", "即時抓取、結算與驗證，不落盤"),
        ("write", "只追加新預測及確認結果"),
        ("verify", "離線核對全部公開批次與榜單"),
    ]:
        args.add_argument(
            "--" + k, dest="mode", action="store_const", const=k, help=help_text
        )
    mode = parser.parse_args().mode
    fd = os.open(ROOT, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        print(
            json.dumps(
                execute(mode), ensure_ascii=False, sort_keys=True, allow_nan=False
            )
        )
    finally:
        os.close(fd)


if __name__ == "__main__":
    main()
