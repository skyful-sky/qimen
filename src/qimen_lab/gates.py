"""各關交付物及版本條件。"""
import json
import subprocess
from pathlib import Path

REPORTS = {
    "G0": "stage0_engine_and_vault_audit.md",
    "G1": "stage1_track0_and_ceiling.md",
    "G2-A": "stage2_natal_ablation_and_shensha_ranking.md",
    "G2-B": "stage3_horary_timestamp_benchmark.md",
    "G2-C": "stage4_fusion_and_new_rules.md",
    "G3": "FINAL_EMPIRICAL_WHITE_PAPER.md",
    "G4": "gate4_readiness.md",
}


def synced(root: Path) -> bool:
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root, text=True).strip()

    return not git("status", "--porcelain") and git("rev-parse", "HEAD") == git("rev-parse", "origin/main")


def next_stage_allowed(root: Path, gate: str, evidence: dict) -> bool:
    if gate not in REPORTS or evidence.get("status") != "passed":
        return False
    state = json.loads((root / "state/PROJECT_STATE.json").read_text(encoding="utf8"))
    if state["gates"].get(gate) != evidence or not (root / "reports" / REPORTS[gate]).is_file():
        return False
    if gate == "G0":
        if not (state["vault_materialized"] and state["vault_sealed"] and state["unseal_count"] == 0):
            return False
        for name, minimum in [("pillars", 1), ("iztro", 10000), ("renhuai", 1), ("kinliuren", 8640), ("editions", 17)]:
            metric = evidence.get(name) or {}
            if metric.get("total", 0) < minimum or metric.get("matched") != metric["total"]:
                return False
    return synced(root)
