from pathlib import Path

from qimen_lab.gates import next_stage_allowed


def test_incomplete_stage_cannot_advance():
    assert not next_stage_allowed(Path(__file__).resolve().parents[1], "G0", {"status": "pending"})
