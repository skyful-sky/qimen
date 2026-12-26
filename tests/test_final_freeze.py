"""只對公開版本與暫存的普通檔做完整性測試，不模擬競賽或研究結果。"""

import json
import subprocess

import pytest

from qimen_lab.data.common import ROOT
from qimen_lab.final_freeze import (
    BASIC,
    CUSTODY,
    LEDGER,
    STATE,
    in_scope,
    inventory,
    public_file,
    require_pending,
    route_files,
    verify,
)
from qimen_lab.gates import REPORTS, next_stage_allowed
from qimen_lab.ledger import append_many
from qimen_lab.vault import FILES, FROZEN, sha256


def test_strict_public_paths(tmp_path):
    assert in_scope(CUSTODY)
    assert not in_scope(str(FROZEN))
    for name in FILES:
        assert not in_scope("data/vault_sealed/" + name)
        assert not in_scope("models/" + name)
    for name in (
        "data/raw/a",
        "data/restricted/a",
        "data/confirmation/a",
        "reports/terminal/a",
        "configs/../a",
        "/scripts/a",
        "data/vault_sealed/other.json",
    ):
        with pytest.raises(PermissionError):
            public_file(tmp_path, name)
    d = tmp_path / "data"
    d.mkdir()
    (d / "features").symlink_to(tmp_path, target_is_directory=True)
    (tmp_path / "test").write_text("只測路徑")
    with pytest.raises(PermissionError):
        public_file(tmp_path, "data/features/test")
    (tmp_path / "AGENTS.md").hardlink_to(tmp_path / "test")
    with pytest.raises(PermissionError):
        public_file(tmp_path, "AGENTS.md")


def test_inventory_checks_git_and_file_set(tmp_path):
    def git(*args):
        return subprocess.check_output(["git", *args], text=True, cwd=tmp_path).strip()

    git("init", "-q")
    for name in BASIC:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("")
    git("add", "--", *sorted(BASIC))
    git(
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "測試",
    )
    base = git("rev-parse", "HEAD")
    assert inventory(tmp_path, base) == {k: sha256(tmp_path / k) for k in BASIC}
    path = tmp_path / "AGENTS.md"
    path.write_text("變動")
    with pytest.raises(PermissionError, match="不一致"):
        inventory(tmp_path, base)
    path.write_text("")
    (tmp_path / "configs").mkdir()
    (tmp_path / "configs/extra").touch()
    git("add", "--", "configs/extra")
    with pytest.raises(PermissionError, match="增刪"):
        inventory(tmp_path, base)


@pytest.mark.parametrize("hold", [True, None, 0, "false"])
def test_hold_is_fail_closed(tmp_path, hold):
    gate = {"status": "passed"}
    p = tmp_path / STATE
    p.parent.mkdir()
    state = {"gates": {"G2-C": gate}}
    if hold is not None:
        state["unseal_hold"] = hold
    p.write_text(json.dumps(state))
    r = tmp_path / "reports" / REPORTS["G2-C"]
    r.parent.mkdir()
    r.touch()
    assert not next_stage_allowed(tmp_path, "G2-C", gate)


def test_no_ledger_extension_after_freeze(tmp_path):
    marker = tmp_path / FROZEN
    marker.parent.mkdir()
    marker.touch()
    journal = tmp_path / LEDGER
    journal.parent.mkdir()
    with pytest.raises(PermissionError, match="禁止追加"):
        append_many(journal, [])
    assert not journal.exists()


def test_stop_and_frozen_integrity():
    s = json.loads((ROOT / STATE).read_bytes())
    if s["stage"] != "Stage 4" or s.get("substage") != "Stage 4.5":
        return
    require_pending(ROOT, s)
    assert not next_stage_allowed(ROOT, "G2-C", s["gates"]["G2-C"])
    for field, value in [
        ("unseal_count", 1),
        ("unseal_hold", None),
        ("vault_sealed", False),
        ("active_hypotheses", ["尚未結案"]),
    ]:
        with pytest.raises(PermissionError):
            require_pending(ROOT, {**s, field: value})
    if not (ROOT / FROZEN).exists():
        assert s["gates"]["G2-C"]["status"] == "pending"
        return
    m = verify(ROOT)
    assert m["ledger"] == {"registered": 4306, "closed": 4306, "domain_batches": 1167}
    assert m["terminal_comparisons"] == 24872
    assert m["files"][LEDGER] == sha256(ROOT / LEDGER)
    assert {k for k in m["files"] if k.startswith("data/vault_sealed/")} == {CUSTODY}
    assert len([k for k in m["files"] if k.startswith("models/")]) == 48
    assert set(m["routes"]) == {"T0", "R1", "R2", "R3", "R4"}
    with pytest.raises(PermissionError):
        route_files(
            {
                k: v
                for k, v in m["files"].items()
                if k != "configs/interaction_rules.json"
            }
        )
