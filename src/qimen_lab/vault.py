"""封存完整性及單次通行條件。第 0 至第 4 階段只允許 stat 與公開清單。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
from datetime import UTC, datetime
from pathlib import Path

from qimen_lab.gates import synced

VAULT = Path("data/vault_sealed")
FROZEN = Path("configs/frozen_models_manifest.json")
CLAIM = Path("state/gate3_claim.json")
RECEIPT = Path("reports/gate3_vault_receipt.json")
FILES = {
    "vault_answers.parquet": 540,
    "vault_cases.parquet": 112,
    "vault_questions.parquet": 540,
}


def ensure(ok, message):
    if not ok:
        raise PermissionError(message)


def sha256(path: Path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def check_seal(root: Path):
    folder = root / VAULT
    ensure(not folder.is_symlink() and folder.is_dir(), "缺封存目錄")
    manifest = json.loads((folder / "manifest_sha256.json").read_bytes())
    ensure(
        {k: v["rows"] for k, v in manifest["files"].items()} == FILES, "封存清單不完整"
    )
    ensure(
        manifest["gold"] + manifest["silver"] == 540 and manifest["excluded"] == 15,
        "題數不符",
    )
    for name, entry in manifest["files"].items():
        p = folder / name
        ensure(
            p.is_file()
            and not p.is_symlink()
            and p.stat().st_size == entry["bytes"]
            and stat.S_IMODE(p.stat().st_mode) == 0
            and re.fullmatch(r"[0-9a-f]{64}", entry["sha256"]),
            "封存權限或大小異常",
        )
    return manifest


def preflight(root: Path):
    state = json.loads((root / "state/PROJECT_STATE.json").read_bytes())
    ensure(
        state["stage"] == "Stage 5"
        and state.get("unseal_hold") is False
        and state["vault_materialized"]
        and state["vault_sealed"]
        and state["unseal_count"] == 0,
        "目前階段禁止解封",
    )
    for gate in ("G0", "G1", "G2-A", "G2-B", "G2-C"):
        event = state["gates"][gate]
        ensure(
            isinstance(event, dict) and event.get("status") == "passed",
            "前置驗收尚未完成",
        )
    ensure(
        not (root / CLAIM).exists() and not (root / RECEIPT).exists(),
        "一次通行權已使用",
    )
    ensure(synced(root), "有未提交或未推送變更")
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True
    ).strip()
    remote = subprocess.check_output(
        ["git", "ls-remote", "origin", "refs/heads/main"], cwd=root, text=True
    )
    ensure(remote.split()[0] == head, "遠端主分支不符")
    frozen = json.loads((root / FROZEN).read_bytes())
    ensure(sha256(root / FROZEN) == state["frozen_sha256"], "凍結版本有異")
    hashes = frozen["files"]
    required = {
        "configs/school_params.yaml",
        "experiments/forking_paths_ledger.jsonl",
        "data/vault_sealed/manifest_sha256.json",
        "scripts/unseal_vault_once.py",
        "src/qimen_lab/frozen_eval.py",
        "src/qimen_lab/vault.py",
    }
    ensure(
        required <= hashes.keys()
        and all(frozen["routes"].get(k) for k in ("R1", "R2", "R3", "R4", "T0")),
        "凍結模組不全",
    )
    for name, digest in hashes.items():
        path = root / name
        ensure(
            path.resolve().is_relative_to(root.resolve())
            and not path.is_symlink()
            and not (
                path.resolve().is_relative_to((root / VAULT).resolve())
                and path.suffix != ".json"
            )
            and path.is_file()
            and sha256(path) == digest,
            "凍結檔案校驗失敗",
        )
    for paths in frozen["routes"].values():
        ensure(all(f in hashes for f in paths), "權重未鎖定")
    return head, frozen, check_seal(root)


def write_once(p: Path, data: dict):
    record = (
        json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False)
        + "\n"
    ).encode()
    with p.open("xb") as f:
        f.write(record)
        f.flush()
        os.fsync(f.fileno())
    p.chmod(0o400)


def unseal_once(root: Path):
    """所有程式和權重在申領前載入。申領後任何例外皆保留已使用狀態。"""
    head, frozen, manifest = preflight(root)
    from qimen_lab.frozen_eval import load_evaluator

    evaluate = load_evaluator(root, frozen)
    claim = {
        "git_sha": head,
        "utc": datetime.now(UTC).isoformat(),
        "frozen_sha256": sha256(root / FROZEN),
        "manifest_sha256": sha256(root / VAULT / "manifest_sha256.json"),
    }
    write_once(root / CLAIM, claim)
    order = iter(
        ("vault_questions.parquet", "vault_cases.parquet", "vault_answers.parquet")
    )

    def read_next(name):
        ensure(name == next(order, None), "申領次序異常")
        if name == "vault_answers.parquet":
            marker = root / "state/gate3_predictions.json"
            ensure(
                marker.is_file()
                and not marker.is_symlink()
                and json.loads(marker.read_bytes())["claim_sha256"]
                == sha256(root / CLAIM),
                "尚未承諾本批預測",
            )
        p = root / VAULT / name
        ensure(
            not p.is_symlink()
            and p.stat().st_nlink == 1
            and stat.S_IMODE(p.stat().st_mode) == 0,
            "競賽保管異常",
        )
        try:
            p.chmod(0o400)
            data = p.read_bytes()
        finally:
            p.chmod(0)
        ensure(
            hashlib.sha256(data).hexdigest() == manifest["files"][name]["sha256"],
            "封存摘要不符",
        )
        return data

    public = evaluate(read_next)
    ensure(next(order, None) is None, "申領不完整")
    write_once(
        root / RECEIPT,
        dict(claim=claim, completed=datetime.now(UTC).isoformat(), summary=public),
    )
