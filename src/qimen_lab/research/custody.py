"""開放區確認段及終期段的權限。兩者的主張、時間與摘要獨立。"""

import io
import json
import stat
import subprocess
from datetime import UTC, datetime

import pandas as pd

from ..data.splits import DYNAMIC, NATAL, ROOT, path, schema_guard, sha, verify
from ..gates import synced
from ..vault import CLAIM, FROZEN, check_seal, ensure, sha256, write_once

STAGES = {"natal": ("Stage 2", NATAL), "dynamic": ("Stage 3", DYNAMIC)}


def read_json(p):
    return json.loads(p.read_bytes())


def head():
    return subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()


def require_pushed():
    ensure(synced(ROOT), "工作區未同步")
    tip = subprocess.check_output(
        ["git", "ls-remote", "origin", "refs/heads/main"], cwd=ROOT, text=True
    ).split()[0]
    ensure(tip == head(), "遠端版本不同")


def manifest(stage):
    if stage not in STAGES:
        raise ValueError("未定義的確認分區")
    return ROOT / f"configs/{stage}_oot_freeze.json"


def claim_file(stage, name):
    ensure(stage in STAGES and name in STAGES[stage][1], "分區與來源錯配")
    return ROOT / f"state/oot_{stage}_{name}.json"


def guard_stage(stage):
    s = read_json(ROOT / "state/PROJECT_STATE.json")
    ensure(
        s["stage"] == STAGES[stage][0] and s["vault_sealed"] and s["unseal_count"] == 0,
        "開放區確認不在可用階段",
    )
    ensure(not (ROOT / CLAIM).exists(), "終期已申領")
    check_seal(ROOT)
    ensure(
        s["discovery_sha256"] == sha256(ROOT / "data/discovery/manifest_sha256.json"),
        "資料總清單異動",
    )
    for name in STAGES[stage][1]:
        verify(name)


def check_commit(stage):
    guard_stage(stage)
    require_pushed()
    m = read_json(manifest(stage))
    ensure(
        m["phase"] == stage and set(m["datasets"]) == set(STAGES[stage][1]),
        "凍結清單不完整",
    )
    required = {
        "experiments/forking_paths_ledger.jsonl",
        "package.json",
        "package-lock.json",
        "pyproject.toml",
        "configs/school_params.yaml",
        "configs/learning_plan.json",
        "src/qimen_lab/research/custody.py",
        "scripts/confirm_oot.py",
        f"configs/{stage}_trials.json",
    }
    required.update(f"models/{stage}/{name}.json" for name in STAGES[stage][1])
    ensure(required <= m["files"].keys(), "遺漏凍結檔")
    for name, ref in m["files"].items():
        p = ROOT / name
        ensure(
            p.is_file()
            and not p.is_symlink()
            and p.resolve().is_relative_to(ROOT)
            and p.parts[len(ROOT.parts)]
            in (
                "src",
                "scripts",
                "configs",
                "models",
                "experiments",
                "reports",
                "package-lock.json",
                "package.json",
                "pyproject.toml",
            )
            and sha256(p) == ref,
            "凍結版本不符",
        )
    return m


def _claimed(name, part):
    from ..vault import RECEIPT

    ensure(name in NATAL + DYNAMIC, "來源沒有登記")
    phase = "natal" if name in NATAL else "dynamic"
    if part == "oot":
        expected = STAGES[phase][0]
        claim = claim_file(phase, name)
        receipt = ROOT / f"state/oot_{phase}_{name}_pred.json"
        lock = manifest(phase)
        digest_name = "freeze_sha256"
    elif part == "confirmation":
        expected = "Stage 5"
        claim = ROOT / f"state/final_{name}.json"
        receipt = ROOT / RECEIPT
        lock = ROOT / FROZEN
        digest_name = "frozen_sha256"
        ensure((ROOT / CLAIM).is_file(), "終期未申領")
    else:
        raise PermissionError("分區無效")
    state = read_json(ROOT / "state/PROJECT_STATE.json")
    ensure(
        state["stage"] == expected
        and state["vault_sealed"]
        and state["unseal_count"] == 0
        and not receipt.exists()
        and claim.is_file()
        and not claim.is_symlink(),
        "沒有本次保留段申領資格",
    )
    record = read_json(claim)
    ensure(
        record["source"] == name
        and record["git_sha"] == head()
        and record[digest_name] == sha256(lock),
        "申領用途與版本不同",
    )
    return record["data_sha256"]


def _read(name, part):
    """只在申領成功後於記憶體內核對明文。讀取後立即復原權限。"""
    ensure(part in {"oot", "confirmation"}, "不能改動發現區")
    expected = _claimed(name, part)
    meta = verify(name)["parts"][part]
    ensure(expected == meta["sha256"], "申領與原始隔離摘要不同")
    p = path(name, part)
    ensure(
        not p.is_symlink()
        and p.stat().st_nlink == 1
        and stat.S_IMODE(p.stat().st_mode) == 0,
        "隔離權限或硬連結異常",
    )
    try:
        p.chmod(0o400)
        raw = p.read_bytes()
    finally:
        p.chmod(0)
    ensure(sha(raw) == meta["sha256"], "資料摘要異動")
    d = pd.read_parquet(io.BytesIO(raw))
    schema_guard(d)
    ensure(
        len(d) == meta["rows"]
        and d.block.min() == meta["first_block"]
        and d.block.max() == meta["last_block"],
        "時間範圍或資料筆數不符",
    )
    return d


class OpenConfirmation:
    """每批一次，先寫排他申領再讀。重新啟動只可處理未申領的來源。"""

    def __init__(self, stage):
        self.freeze = check_commit(stage)
        self.stage = stage
        self.sha = head()
        self.digest = sha256(manifest(stage))

    def read_once(self, name):
        p = claim_file(self.stage, name)
        ensure(not p.exists(), "時外來源已申領")
        ensure(
            head() == self.sha and self.digest == sha256(manifest(self.stage)),
            "申領版本已改變",
        )
        ensure(
            not (ROOT / f"reports/{self.stage}/{name}_oot.json").exists(),
            "已有確認報告",
        )
        guard_stage(self.stage)
        meta = verify(name)["parts"]["oot"]
        record = {
            "timestamp_utc": datetime.now(UTC).isoformat(),
            "git_sha": self.sha,
            "source": name,
            "freeze_sha256": self.digest,
            "data_sha256": meta["sha256"],
            "rows": meta["rows"],
        }
        write_once(p, record)
        return _read(name, "oot")


def final_once(name):
    """只有 G3 成功申領後、寫出最終收據前允許取得終期資料。"""
    from ..vault import RECEIPT

    state = read_json(ROOT / "state/PROJECT_STATE.json")
    ensure(
        state["stage"] == "Stage 5"
        and state["vault_sealed"]
        and state["unseal_count"] == 0,
        "尚未進入終期",
    )
    ensure(
        (ROOT / CLAIM).is_file() and not (ROOT / RECEIPT).exists(),
        "缺終期申領或已有收據",
    )
    claim = read_json(ROOT / CLAIM)
    ensure(
        claim["git_sha"] == head()
        and claim["frozen_sha256"] == sha256(ROOT / FROZEN) == state["frozen_sha256"],
        "終期版本不符",
    )
    meta = verify(name)["parts"]["confirmation"]
    write_once(
        ROOT / f"state/final_{name}.json",
        dict(**claim, source=name, data_sha256=meta["sha256"]),
    )
    return _read(name, "confirmation")
