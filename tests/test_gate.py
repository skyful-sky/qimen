from pathlib import Path

from qimen_lab.gates import next_stage_allowed


def test_incomplete_stage_cannot_advance():
    assert not next_stage_allowed(
        Path(__file__).resolve().parents[1], "G0", {"status": "pending"}
    )


def test_stage0_public_evidence_when_materialized():
    import json
    from qimen_lab.ledger import read_events

    root = Path(__file__).resolve().parents[1]
    state = json.loads((root / "state/PROJECT_STATE.json").read_bytes())
    if not state["vault_materialized"]:
        return
    audit = json.loads((root / "reports/contest_audit.json").read_bytes())
    evidence = state["gates"]["G0"]
    assert len(audit["editions"]) == 17 and audit["total"] == 555
    assert audit["gold"] + audit["silver"] == 540 and audit["excluded"] == 15
    assert sum(row["five_choices"] for row in audit["editions"]) == 29
    assert evidence["kinliuren"]["matched"] == 8640
    assert evidence["iztro"]["matched"] >= 10000
    ledger = read_events(root / "experiments/forking_paths_ledger.jsonl")
    assert (
        len(
            {
                row["exp_id"]
                for row in ledger
                if row["track"] == "G0" and row["event"] == "close"
            }
        )
        == 11
    )
    manifest = json.loads(
        (root / "data/vault_sealed/manifest_sha256.json").read_bytes()
    )
    assert manifest["gold"] == audit["gold"]
    if (root / "data/vault_sealed/vault_answers.parquet").exists():
        from qimen_lab.vault import check_seal

        check_seal(root)


def test_first_stage_point_cannot_pass_with_missing_controls():
    from qimen_lab.gates import first_stage_evidence

    assert not first_stage_evidence(
        Path("."), dict(gates={"G1": dict(status="passed")}, discovery_sealed=False)
    )
