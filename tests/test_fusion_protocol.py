import json

from qimen_lab.data.splits import NAMES
from qimen_lab.fusion.protocol import PLAN, PREREG, development, levels
from qimen_lab.research.controls import with_offsets


def test_fusion_contract_and_cutoff():
    tasks = json.loads(PREREG.read_bytes())
    assert set(tasks) == set(NAMES)
    assert not tasks["fomc"]["mining"]
    assert all(tasks[k]["mining"] for k in tasks if k != "fomc")
    for name, t in tasks.items():
        assert len(t["models"]) <= 5 and t["inputs"] == levels(name)
        assert all(s.startswith(("R2-", "R3-")) for s in t["inputs"])
        assert not any(
            q.startswith(tuple(PLAN["inputs"]["exclusions"])) for q in t["inputs"]
        )
    d = with_offsets("market")
    train = d.iloc[development("market", d)]
    assert len(train) == tasks["market"]["initial_n"]
    assert train.fold.max() == -1 and train.settled.max() < d[d.fold == 0].ts.min()
    assert set(train.parent).isdisjoint(d[d.fold >= 0].parent)
