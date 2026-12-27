"""已核准的一次性命令。僅由原始腳本申領和評分。附錄不建立任何保留資料讀取入口。"""

from __future__ import annotations

import runpy
import sys

from qimen_lab.data.common import ROOT
from qimen_lab.expansion.execution import pack, write_once
from qimen_lab.research.custody import read_json, require_pushed
from qimen_lab.vault import CLAIM, FROZEN, RECEIPT, ensure, sha256

from .observe import Recorder

PLAN_PATH = ROOT / "state/gate3_measurement.json"
APPENDIX = ROOT / "reports/terminal/supplement.json.zst"
MAIN = ROOT / "scripts/unseal_vault_once.py"


def main():
    ensure(
        len(sys.argv) == 1
        and not any((ROOT / p).exists() for p in (CLAIM, RECEIPT, APPENDIX)),
        "不得重試",
    )
    require_pushed()
    spec = read_json(PLAN_PATH)
    s = read_json(ROOT / "state/PROJECT_STATE.json")
    allowed = {
        "audit/__init__.py",
        "audit/gate3.py",
        "audit/observe.py",
        "audit/check_open.py",
        "audit/MEASUREMENT.md",
        "tests/test_gate3_measurement.py",
    }
    approval = ROOT / "state/gate3_authorization.json"
    ensure(
        s["stage"] == "Stage 5"
        and s["unseal_hold"] is False
        and s["unseal_count"] == 0
        and s["gates"]["G3"]["measurement_sha256"] == sha256(PLAN_PATH)
        and sha256(ROOT / FROZEN) == spec["frozen_sha256"]
        and s["gates"]["G3"]["authorization_sha256"] == sha256(approval)
        and read_json(approval)["frozen_sha256"] == spec["frozen_sha256"]
        and spec["files"].keys() == allowed
        and all(
            (ROOT / p).resolve() == ROOT / p and sha256(ROOT / p) == h
            for p, h in spec["files"].items()
        ),
        "測量計畫或保管狀態不符",
    )
    recorder = Recorder()
    with recorder.observe():
        runpy.run_path(str(MAIN), run_name="__main__")
    ensure((ROOT / RECEIPT).is_file(), "未有正式收據")
    blob = pack(
        {
            "receipt_sha256": sha256(ROOT / RECEIPT),
            "measurement_sha256": sha256(PLAN_PATH),
            "subsets": recorder.panels,
            "directions": recorder.directions,
            "errors": recorder.errors,
        }
    )
    write_once(APPENDIX, blob)
    APPENDIX.chmod(0o400)
    print(
        "附錄分區與任務",
        len(recorder.panels),
        len(recorder.directions),
        "監測異常",
        len(recorder.errors),
    )


if __name__ == "__main__":
    main()
