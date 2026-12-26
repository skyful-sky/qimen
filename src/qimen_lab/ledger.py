"""預登記及結案採雙紀錄。輸入路徑僅由研究管理程式提供。"""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import UTC, datetime
from pathlib import Path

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


def append_event(
    path: Path,
    exp_id: str,
    track: str,
    hypothesis: str,
    split: str,
    event: str,
    **results,
) -> None:
    append_many(path, [(exp_id, track, hypothesis, split, event, results)])


def append_many(path: Path, entries):
    """逐列串接雜湊。先驗證整批，再以同一追加寫入，避免半批重複登記。"""
    import os

    if (
        path.name == "forking_paths_ledger.jsonl"
        and (path.parent.parent / "configs/frozen_models_manifest.json").exists()
    ):
        raise PermissionError("硬凍結後禁止追加實驗")
    lock = path.with_suffix(".lock")
    with lock.open("x"):
        pass
    try:
        events = read_events(path)
        previous = (
            hashlib.sha256(path.read_bytes().splitlines()[-1]).hexdigest()
            if events
            else None
        )
        records = {}
        for e in events:
            records.setdefault(e["exp_id"], []).append(e)
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        lines = []
        for exp_id, track, hypothesis, split, event, results in entries:
            trial = records.get(exp_id, [])
            if not all((exp_id, track, hypothesis, split)):
                raise ValueError("試驗識別不完整")
            if event == "register":
                if trial or results:
                    raise ValueError("重複登記或事前包含結果")
            elif event == "close":
                if (
                    len(trial) != 1
                    or trial[0]["event"] != "register"
                    or not results.get("decision")
                ):
                    raise ValueError("必須先登記且只能結案一次")
                if (track, hypothesis, split) != tuple(
                    trial[0][k] for k in ("track", "hypothesis", "split_used")
                ):
                    raise ValueError("不得改寫原始假設")
            else:
                raise ValueError("未知事件")
            if set(results) - set(FIELDS):
                raise ValueError("不允許的結果欄位")
            row = dict(
                exp_id=exp_id,
                event=event,
                timestamp_utc=datetime.now(UTC).isoformat(),
                git_sha=sha,
                track=track,
                hypothesis=hypothesis,
                split_used=split,
                previous=previous,
                **{k: results.get(k) for k in FIELDS},
            )
            line = json.dumps(row, ensure_ascii=False, allow_nan=False).encode()
            previous = hashlib.sha256(line).hexdigest()
            lines.append(line + b"\n")
            records.setdefault(exp_id, []).append(row)
        if not lines:
            raise ValueError("空白登記")
        with path.open("ab") as f:
            f.write(b"".join(lines))
            f.flush()
            os.fsync(f.fileno())
    finally:
        lock.unlink()
