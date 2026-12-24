"""只在規則清單及登記都已推送後做首次融合。"""

import argparse
import subprocess

from qimen_lab.data.splits import NAMES, ROOT
from qimen_lab.fusion.execution import execute
from qimen_lab.fusion.protocol import PROPOSALS, require_phase
from qimen_lab.research.custody import require_pushed
from qimen_lab.vault import ensure

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("names", nargs="*")
    args = parser.parse_args()
    require_phase()
    require_pushed()
    ensure(
        subprocess.check_output(
            ["git", "show", "HEAD:configs/interaction_rules.json"], cwd=ROOT
        )
        == PROPOSALS.read_bytes(),
        "尚未登記候選",
    )
    for n in args.names or NAMES:
        ensure(n in NAMES, "未知來源")
        execute(n)
