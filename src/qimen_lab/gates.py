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

    return not git("status", "--porcelain") and git("rev-parse", "HEAD") == git(
        "rev-parse", "origin/main"
    )


def next_stage_allowed(root: Path, gate: str, evidence: dict) -> bool:
    if gate not in REPORTS or evidence.get("status") != "passed":
        return False
    state = json.loads((root / "state/PROJECT_STATE.json").read_text(encoding="utf8"))
    if (
        state["gates"].get(gate) != evidence
        or not (root / "reports" / REPORTS[gate]).is_file()
    ):
        return False
    if gate == "G0":
        if not (
            state["vault_materialized"]
            and state["vault_sealed"]
            and state["unseal_count"] == 0
        ):
            return False
        for name, minimum in [
            ("pillars", 1),
            ("iztro", 10000),
            ("renhuai", 1),
            ("kinliuren", 8640),
            ("editions", 17),
        ]:
            metric = evidence.get(name) or {}
            if (
                metric.get("total", 0) < minimum
                or metric.get("matched") != metric["total"]
            ):
                return False
    if gate == "G1" and not first_stage_evidence(root, state):
        return False
    return synced(root)


def first_stage_evidence(root: Path, state: dict) -> bool:
    """只核驗摘要。不可因狀態檔有 passed 字樣便跳過實測值。"""
    from hashlib import sha256
    from qimen_lab.ledger import read_events

    gate = state["gates"]["G1"]
    if not (
        state.get("discovery_sealed")
        and state.get("vault_sealed")
        and state.get("unseal_count") == 0
    ):
        return False
    folder = root / "reports/baselines"

    def read(name):
        return json.loads((folder / f"{name}.json").read_bytes())

    if not all(
        0 <= gate["ece"][k] < 0.05 and gate["ece"][k] == read(k)["T0-Stat"]["ece"]
        for k in ("wikidata", "cura", "football")
    ):
        return False
    tests = read("chart_twins")
    parser = read("parser")
    if not (
        len(tests) == 5
        and all(a["permutations"] == 1000 for a in tests.values())
        and parser["valid_rate"] >= 0.98
        and parser["isolated_exact"] / parser["total"] >= 0.98
    ):
        return False
    custody = root / "data/discovery/manifest_sha256.json"
    if not custody.exists() or sha256(custody.read_bytes()).hexdigest() != state.get(
        "discovery_sha256"
    ):
        return False
    data = json.loads(custody.read_bytes())["datasets"]
    if len(data) != 9 or any(data[k]["rows"] != gate["split"].get(k) for k in data):
        return False
    uncertainty = read("uncertainty")
    if set(uncertainty) != set(data) or any(
        v["replicates"] != 2000 for v in uncertainty.values()
    ):
        return False
    ledger = read_events(root / "experiments/forking_paths_ledger.jsonl")
    ids = [e["exp_id"] for e in ledger if e["exp_id"].startswith("G1-")]
    return len(set(ids)) >= 14 and all(ids.count(i) == 2 for i in set(ids))
