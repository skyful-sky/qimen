from qimen_lab.ledger import append_event, read_events
import pytest


def test_preregister_before_completion_and_never_rewrite(tmp_path):
    path = tmp_path / "experiments.jsonl"
    with pytest.raises(ValueError):
        append_event(path, "before", "G0", "引擎", "排盤", "close")
    append_event(path, "first", "G0", "引擎", "排盤", "register")
    start = path.read_bytes()
    with pytest.raises(ValueError):
        append_event(path, "first", "G0", "引擎", "排盤", "register")
    append_event(path, "first", "G0", "引擎", "排盤", "close", decision="已核對")
    assert path.read_bytes().startswith(start)
    assert [e["event"] for e in read_events(path)] == ["register", "close"]
    with pytest.raises(ValueError):
        append_event(path, "first", "G0", "引擎", "排盤", "close", decision="再次核對")
