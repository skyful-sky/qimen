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
    if gate == "G2-C":
        if state.get("unseal_hold") is not False:
            return False
        from .final_freeze import verify

        try:
            verify(root, require_hold=False)
        except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError):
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
    if gate in ("G2-A", "G2-B") and not model_stage_evidence(root, state, gate):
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


def model_stage_evidence(root: Path, state: dict, gate: str) -> bool:
    """只讀摘要，核對事前清單、時外申領、模型與實際檢定數。"""
    import hashlib
    from qimen_lab.ledger import read_events

    if (
        gate not in ("G2-A", "G2-B")
        or not state.get("vault_sealed")
        or state.get("unseal_count") != 0
    ):
        return False
    section, trial = ("natal", "G2A") if gate == "G2-A" else ("dynamic", "G2B")
    evidence = state["gates"][gate]

    def read(name):
        return json.loads((root / name).read_bytes())

    def digest(path):
        return hashlib.sha256((root / path).read_bytes()).hexdigest()

    folder = Path("reports") / section
    frozen = f"configs/{section}_oot_freeze.json"
    if not (root / frozen).is_file() or digest(frozen) != evidence.get("freeze_sha256"):
        return False
    config = read(frozen)
    design = read(f"configs/{section}_trials.json")
    if set(config["datasets"]) != set(design) or (
        gate == "G2-A"
        and not 300 <= len(read("configs/natal_rules.json")["rules"]) <= 500
    ):
        return False
    if gate == "G2-B":
        materials = read("configs/telemetry.lock.json")
        engine = read(folder / "engine_audit.json")
        if engine["n"] < 200 or engine["matched"] != engine["denominators"]:
            return False
        for key, meta in materials.items():
            if digest(f"data/telemetry/{key}.parquet") != meta["table_sha256"]:
                return False
        checks = read(folder / "table_checks.json")
        for source, detail in checks.items():
            if (
                digest(f"data/features/dynamic/{source}.parquet") != detail["sha256"]
                or detail["verified"] != detail["n"]
            ):
                return False
        if (
            set(checks) != set(design)
            or len(read("configs/dynamic_rules.json")["rules"])
            != evidence["dynamic_rules"]
        ):
            return False
    for split in ("oof", "oot"):
        total = 0
        for name in design:
            r = read(folder / f"{name}_{split}.json")
            if r["permutations"] != 1000 or r["baseline"]["n"] <= 0:
                return False
            if gate == "G2-B":
                from .dynamic.telemetry import TYPES

                if r.get("shift", {}).get("permutations") != 1000 or set(
                    r.get("exposure", {})
                ) != set(TYPES[name]):
                    return False
                if (
                    split == "oof"
                    and name in ("football", "quake")
                    and r["baseline"]["n"] < 10000 * (2 if name == "quake" else 1)
                ):
                    return False
                if (
                    name == "quake"
                    and 2 * r["paired"]["R2-standard"]["n"] != r["baseline"]["n"]
                ):
                    return False
            if split == "oot":
                claim = read(f"state/oot_{section}_{name}.json")
                mark = read(f"state/oot_{section}_{name}_pred.json")
                meta = read(f"data/discovery/manifests/{name}.json")["parts"]["oot"]
                if not (
                    claim["freeze_sha256"]
                    == r["freeze_sha256"]
                    == digest(frozen)
                    == mark["freeze_sha256"]
                    and claim["data_sha256"] == meta["sha256"]
                    and mark["prediction_sha256"] == r["prediction_sha256"]
                    and r["baseline"]["n"]
                    == mark["n"]
                    == meta["rows"] * (2 if name == "quake" else 1)
                ):
                    return False
            if set(r["models"]) != {
                k for k in design[name]["trials"] if not k.startswith("UNIT-")
            }:
                return False
            if set(r["rules"]) != {
                v for g in design[name]["units"].values() for v in g
            }:
                return False
            total += len(r["models"]) + len(r["rules"])
            path = f"models/{section}/{name}.json"
            if digest(path) != config["files"].get(path):
                return False
        if total != evidence.get("family_size") or total != config["family_size"]:
            return False
        for kind in ("models", "rules"):
            p = root / folder / f"{kind}_{split}.tsv"
            if not p.is_file() or not {"holm", "bh", "tost_holm", "perm_p"}.issubset(
                p.read_text().splitlines()[0].split("\t")
            ):
                return False
    ids = [
        e["exp_id"]
        for e in read_events(root / "experiments/forking_paths_ledger.jsonl")
        if e["exp_id"].startswith(trial + "-")
    ]
    return bool(ids) and all(ids.count(i) == 2 for i in set(ids))
