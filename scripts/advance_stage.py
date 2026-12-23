"""只有在當前版本驗收及推送均確認後才更新階段。不執行模型或解封。"""

from datetime import UTC, datetime
import json
from pathlib import Path
import subprocess

from qimen_lab.gates import REPORTS, next_stage_allowed
from qimen_lab.vault import FROZEN, check_seal, sha256

ROOT = Path(__file__).resolve().parents[1]


def main():
    p = ROOT / "state/PROJECT_STATE.json"
    state = json.loads(p.read_bytes())
    n = int(state["stage"].split()[-1])
    gate = list(REPORTS)[n]
    if not next_stage_allowed(ROOT, gate, state["gates"][gate]):
        raise SystemExit(f"{gate} 尚未通過或未同步")
    head = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    remote = subprocess.check_output(
        ["git", "ls-remote", "origin", "refs/heads/main"], cwd=ROOT, text=True
    )
    if remote.split()[0] != head:
        raise SystemExit("主分支不同步")
    if n <= 4:
        check_seal(ROOT)
    if 1 <= n <= 4:
        from qimen_lab.data.custody import check_sources

        if check_sources() != state["discovery_sha256"]:
            raise SystemExit("開放資料保管狀態有異")
    if n == 4:
        state["frozen_sha256"] = sha256(ROOT / FROZEN)
    state.setdefault("pushed_gates", {})[gate] = head
    state["stage"] = f"Stage {n + 1}" if n < 6 else "ALL_STAGES_COMPLETE"
    state["updated_utc"] = datetime.now(UTC).isoformat()
    p.write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n")
    with (ROOT / "PROGRESS.md").open("a", encoding="utf8") as stream:
        stream.write(
            f"\n## {state['stage']}\n\n{gate} 已核驗並推送，驗收提交 `{head}`。\n"
        )
    print(state["stage"], gate, head)


if __name__ == "__main__":
    main()
