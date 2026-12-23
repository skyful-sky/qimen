"""預登記及結案採雙紀錄。輸入路徑僅由研究管理程式提供。"""
from __future__ import annotations

from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import subprocess

FIELDS = ("oof_logloss", "oof_brier", "bss_vs_track0", "raw_p", "fdr_q", "decision")


def read_events(path: Path) -> list[dict]:
    if not path.exists():
        return []
    events = []
    prev = None
    for line in path.read_bytes().splitlines():
        row = json.loads(line)
        if row.get("previous") != prev:
            raise ValueError("實驗紀錄鏈不符")
        prev = hashlib.sha256(line).hexdigest()
        events.append(row)
    return events


def append_event(path: Path, exp_id: str, track: str, hypothesis: str, split: str,
                 event: str, **results) -> None:
    lock = path.with_suffix(".lock")
    with lock.open("x"):
        pass
    try:
        events = read_events(path)
        trial = [e for e in events if e["exp_id"] == exp_id]
        if event == "register":
            if trial or results:
                raise ValueError("重複登記或事前包含結果")
        elif event == "close":
            if len(trial) != 1 or trial[0]["event"] != "register" or not results.get("decision"):
                raise ValueError("必須先登記且只能結案一次")
            if (track, hypothesis, split) != tuple(trial[0][k] for k in ("track", "hypothesis", "split_used")):
                raise ValueError("不得改寫原始假設")
        else:
            raise ValueError("未知事件")
        if set(results) - set(FIELDS):
            raise ValueError("不允許的結果欄位")
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        prev = hashlib.sha256(path.read_bytes().splitlines()[-1]).hexdigest() if events else None
        row = dict(exp_id=exp_id, event=event, timestamp_utc=datetime.now(UTC).isoformat(),
                   git_sha=sha, track=track, hypothesis=hypothesis, split_used=split,
                   previous=prev, **{k: results.get(k) for k in FIELDS})
        with path.open("ab") as f:
            f.write((json.dumps(row, ensure_ascii=False, allow_nan=False) + "\n").encode("utf8"))
    finally:
        lock.unlink()
