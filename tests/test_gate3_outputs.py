"""驗收只核對公開收據、Git 歷史及群體摘要。"""

import json

import pytest

from audit.results import (
    APPROVED,
    CLAIM,
    PRED,
    RECEIPT,
    ROOT,
    SUPP,
    blob,
    corrections,
    digest,
    family,
    read,
    unpack,
    verify,
)


@pytest.fixture(scope="module")
def published():
    return unpack()


def test_receipt_and_entire_family_reconcile():
    result = verify()
    assert result["family"] == {
        "denominator": 24872,
        "observed": 23009,
        "missing": 1863,
    }
    assert result["external_tasks"] == 39
    assert result["models"] + result["rules"] == 23009
    assert result["frozen_sha256"] == APPROVED
    s = read("state/PROJECT_STATE.json")
    assert (
        s["unseal_count"] == 1
        and s["unseal_hold"] is False
        and s["vault_sealed"] is False
    )
    assert s["gates"]["G3"]["receipt_sha256"] == digest(RECEIPT)
    assert s["gates"]["G3"]["supplement_sha256"] == digest(SUPP)
    assert s["active_hypotheses"] == []
    assert digest(CLAIM) == read(PRED)["claim_sha256"]
    assert json.loads(blob(RECEIPT))["summary"]["prediction_sha256"] == digest(PRED)
    assert result == read("reports/terminal/independent.json")


def test_only_public_paths():
    for name in [
        "data/raw/a",
        "data/restricted/life_panels/confirmation/a",
        "data/confirmation/a",
        "data/vault_sealed/vault_answers.parquet",
        "reports/../data/vault_sealed/vault_cases.parquet",
        "data/vault_sealed/vault_questions.parquet",
    ]:
        with pytest.raises(ValueError):
            blob(name)


def test_one_claim_per_external_source(published):
    for folder, pattern, n in [
        ("state", "final_*.json", 18),
        ("state/domains_confirmation", "*.json", 60),
    ]:
        files = list((ROOT / folder).glob(pattern))
        assert (
            len(files) == n and sum(p.stem.endswith("_pred") for p in files) == n // 2
        )
    assert (
        sum(k == "source" for k, _ in published) == 9
        and sum(k == "life" for k, _ in published) == 30
    )
    assert sum(k == "panel" for k, _ in published) == 4
    assert (
        len(
            {
                digest(f"state/domains_confirmation/{k}_pred.json")
                for t, k in published
                if t == "life"
            }
        )
        == 30
    )


def test_receipt_is_not_a_calibration_set(published):
    for k, expected in [
        ("gold", 345),
        ("silver", 195),
        ("pooled", 540),
        ("conservative_gold", 306),
    ]:
        item = published["panel", k]
        assert item["baseline"]["n"] == expected
        assert len(item["models"]) == 75 and item["permutations"] == 1000
        assert item["coverage"]["any_changed"] <= item["coverage"]["mapped"]
        assert "answers" not in item and "qid" not in item
    pooled = published["panel", "pooled"]
    assert pooled["by_year"]["2018"]["trimmed"] is None
    assert (
        pooled["by_year"]["2021"]["n"] == 40
        and len(pooled["by_year"]["2021"]["trimmed"]) == 76
    )
    assert pooled["coverage"]["parsed"] == read(PRED)["parsed"]


def test_calculation_refuses_wrong_reference(published):
    row = list(next(family(published)))
    row[-1] = {**row[-1], "brier": row[-1]["brier"] * 2}
    with pytest.raises(ValueError, match="效應量"):
        corrections([row], 24872)
