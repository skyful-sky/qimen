"""核驗 Git 追蹤檔、歷史累計檔案量、工作流程及實驗紀錄的追加性。只讀取版本資料。"""

import json
from pathlib import Path
import subprocess
from datetime import datetime

from qimen_lab.ledger import read_events, FIELDS

ROOT = Path(__file__).resolve().parents[1]
LEDGER = "experiments/forking_paths_ledger.jsonl"


def git(*args, stdin=None):
    return subprocess.check_output(["git", *args], cwd=ROOT, input=stdin)


def check(ok, msg):
    if not ok:
        raise ValueError(msg)


def ledger_check():
    raw = (ROOT / LEDGER).read_bytes()
    commits = git("rev-list", "--reverse", "HEAD", "--", LEDGER).decode().splitlines()
    previous = b""
    for sha in commits:
        contents = git("show", sha + ":" + LEDGER)
        check(contents.startswith(previous), "過去提交改寫實驗紀錄")
        previous = contents
    check(raw.startswith(previous), "工作區改寫紀錄")
    ids = set(git("rev-list", "HEAD").decode().splitlines())
    opened = {}
    closed = set()
    for r in read_events(ROOT / LEDGER):
        uid = r["exp_id"]
        check(
            r["git_sha"] in ids and all(k in r for k in FIELDS),
            "實驗紀錄缺少版本或欄位",
        )
        check(
            datetime.fromisoformat(r["timestamp_utc"]).utcoffset().total_seconds() == 0,
            "非 UTC 時間",
        )
        if r["event"] == "register":
            check(
                uid not in opened and not any(r[k] is not None for k in FIELDS),
                "重複登記或事前有結果",
            )
            opened[uid] = r
        else:
            check(
                r["event"] == "close"
                and uid in opened
                and uid not in closed
                and r["decision"],
                "結案順序有誤",
            )
            check(
                all(
                    r[k] == opened[uid][k]
                    for k in ("track", "hypothesis", "split_used")
                ),
                "登記的任務已改寫",
            )
            check(r["timestamp_utc"] >= opened[uid]["timestamp_utc"], "結果早於登記")
            closed.add(uid)
    return dict(
        registered=len(opened),
        closed=len(closed),
        active=sorted(opened.keys() - closed),
    )


def audit():
    rows = git("ls-files", "-s", "-z").split(b"\0")
    files = {}
    for row in rows:
        if not row:
            continue
        ids, path = row.split(b"\t", 1)
        name = path.decode()
        check(
            not name.startswith(
                (
                    "data/raw/",
                    "data/restricted/",
                    "data/confirmation/",
                    "data/private/",
                    "data/features_cache/",
                    ".venv/",
                )
            ),
            "原始或暫存資料誤入版本庫",
        )
        check(
            not (name.startswith("data/vault_sealed/") and name.endswith(".parquet")),
            "競賽檔案不可進入版本庫",
        )
        files[name] = ids.split()[1]
    workflows = [k for k in files if k.startswith(".github/workflows/")]
    check(
        not workflows or workflows == [".github/workflows/prospective_oracle.yml"],
        "工作流程清單有異",
    )
    sizes = git(
        "cat-file",
        "--batch-check=%(objectsize)",
        stdin=b"\n".join(files.values()) + b"\n",
    )
    sizes = list(map(int, sizes.splitlines()))
    obj = git("rev-list", "--objects", "--no-object-names", "HEAD")
    checkdata = git("cat-file", "--batch-check=%(objecttype) %(objectsize)", stdin=obj)
    history = [
        int(row.split()[1])
        for row in checkdata.splitlines()
        if row.startswith(b"blob ")
    ]
    check(
        max(sizes + history) < 10_000_000
        and max(sum(sizes), sum(history)) < 150_000_000,
        "單檔或歷史總量超限",
    )
    result = dict(
        tracked=len(files),
        tracked_bytes=sum(sizes),
        history_blob_bytes=sum(history),
        largest_bytes=max(sizes + history),
        workflows=workflows,
    )
    result.update(ledger_check())
    return result


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2))
