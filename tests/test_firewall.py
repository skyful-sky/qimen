import json
import pytest
from qimen_lab.sources import require_packaging


@pytest.mark.parametrize(
    "stage,materialized,count", [("Stage 1", False, 0), ("Stage 0", True, 0), ("Stage 5", True, 1)]
)
def test_no_source_reacquisition(tmp_path, stage, materialized, count):
    (tmp_path / "state").mkdir()
    (tmp_path / "state/PROJECT_STATE.json").write_text(
        json.dumps(
            dict(stage=stage, vault_materialized=materialized, vault_sealed=True, unseal_count=count)
        )
    )
    with pytest.raises(PermissionError):
        require_packaging(tmp_path)


def test_preflight_denied_without_stage_and_exclusive_receipt(tmp_path):
    from qimen_lab.vault import preflight, write_once

    (tmp_path / "state").mkdir()
    s = tmp_path / "state/PROJECT_STATE.json"
    s.write_text(json.dumps({"stage": "Stage 0"}))
    with pytest.raises(PermissionError, match="禁止"):
        preflight(tmp_path)
    p = tmp_path / "receipt.json"
    write_once(p, {"attempt": 1})
    with pytest.raises(FileExistsError):
        write_once(p, {"attempt": 2})
    assert json.loads(p.read_bytes()) == {"attempt": 1}
