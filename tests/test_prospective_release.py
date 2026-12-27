"""從版本中的首批行獨立計算時距、機率、檔案摘要和鏈值。完全不引用發表程式。"""

import hashlib
import json
import re
import subprocess
from collections import Counter
from datetime import datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
STAMP = "b4210b21e20aaa876ff11aaad7064d4bc5d2e49e"
FILE = "predictions/prospective/20261227T092021Z.jsonl"
FIRST_SHA = "3077d4ede106195ff48a6bfa55bcceecf4a94f35a5a14060891c5cde9c1753b3"
TIP = "b4412922318404ab9aa0c9d25a5666e7a1603b998669de92d73bcb6af6494005"


def raw(name):
    return (ROOT / name).read_bytes()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def test_g4_artifacts_and_initial_publication():
    state = json.loads(raw("state/PROJECT_STATE.json"))
    gate = state["gates"]["G4"]
    evidence = raw("reports/gate4_initial_batch.json")
    report = json.loads(evidence)
    run = report["publication"]
    assert gate["status"] == "passed" and gate["initial_commit"] == STAMP
    assert gate["evidence_sha256"] == digest(evidence)
    assert gate["workflow_sha256"] == digest(
        raw(".github/workflows/prospective_oracle.yml")
    )
    assert gate["readiness_sha256"] == digest(raw("reports/gate4_readiness.md"))
    assert state["unseal_count"] == 1 and state["unseal_hold"] is False
    assert (
        gate["implementation_commit"]
        == report["code_commit"]
        == git("rev-parse", STAMP + "^").decode().strip()
    )
    git("merge-base", "--is-ancestor", STAMP, "HEAD")
    assert git("show", STAMP + ":" + FILE) == raw(FILE)
    assert gate["first_batch"] == run["本批"]
    assert not report["dry_run"]["寫入"] and report["dry_run"]["耗秒"] < 60
    assert run["耗秒"] < 60 and run["寫入"] and run["原批數"] == 0 and run["批數"] == 1
    assert run["鏈尾"] == TIP == report["verification"]["鏈尾"] == run["本批"]["tip"]
    assert report["verification"]["統計"] == run["統計"]
    assert digest(raw(FILE)) == FIRST_SHA == run["本批"]["sha256"]
    assert run["本批"]["new"] == 22 and run["本批"]["resolved"] == 0
    assert len(run["來源"]) == 11 and all(x[0] == 200 for x in run["來源"].values())
    text = raw("reports/gate4_readiness.md").decode()
    for x in [
        TIP,
        FIRST_SHA,
        STAMP,
        report["code_commit"],
        gate["protocol_sha256"],
        state["frozen_sha256"],
        state["gates"]["G3"]["receipt_sha256"],
    ]:
        assert x in text
    for ref in re.findall(r"\]\(([^)]+)\)", text):
        if not ref.startswith("https://"):
            p = (ROOT / "reports" / ref).resolve()
            assert p.is_relative_to(ROOT) and p.is_file()
    if state["stage"] == "ALL_STAGES_COMPLETE":
        assert not state["next"] and len(state["pushed_gates"]) == 7
        git("merge-base", "--is-ancestor", state["pushed_gates"]["G4"], "HEAD")


def test_independent_initial_chain_and_quotes():
    data = raw(FILE)
    prev = digest(raw("reports/gate3_vault_receipt.json"))
    rows = []
    for line in data.splitlines():
        row = json.loads(line)
        saved = row.pop("sha256")
        assert row["prev"] == prev
        body = json.dumps(
            row,
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
        prev = digest(body.encode("utf-8"))
        assert saved == prev
        rows.append(row)
    assert prev == TIP and len(rows) == 23
    header = rows[0]
    assert header["kind"] == "batch" and header["new"] == 22 and header["resolved"] == 0
    assert header["plan"] == digest(raw("configs/prospective.json"))
    assert header["frozen"] == digest(raw("configs/frozen_models_manifest.json"))
    assert (
        header["implementation"]
        == json.loads(raw("state/PROJECT_STATE.json"))["gates"]["G4"]["cli_sha256"]
    )
    observed = header["observations"]
    assert observed["eligible"] == {
        "epl": 15,
        "polymarket": 42,
        "football": 0,
        "metaculus": 0,
    }
    assert not observed["hkjfma"]["candidates"]
    for z in observed["sources"].values():
        assert z["http"] == 200 and re.fullmatch("[a-f0-9]{64}", z["sha256"])
        assert observed["started"] <= z["date"] <= header["issued"]
    issued = datetime.fromisoformat(header["issued"])
    assert issued < datetime.fromisoformat(
        git("show", "-s", "--format=%cI", STAMP).decode().strip()
    )
    counts = Counter()
    ids = set()
    parents = set()
    for row in rows[1:]:
        assert row["kind"] == "forecast" and row["issued"] == header["issued"]
        assert row["route"] == "T0" and row["abstain"] is True
        assert {"y", "answer", "outcome", "result", "resolved"}.isdisjoint(row)
        info = row["evidence"]
        hours = (datetime.fromisoformat(row["due"]) - issued).total_seconds() / 3600
        assert 72 <= hours <= 168
        assert (
            0
            <= (issued - datetime.fromisoformat(info["updated"])).total_seconds()
            <= 131
        )
        assert row["key"] not in ids and info["parent"] not in parents
        ids.add(row["key"])
        parents.add(info["parent"])
        feed = row["key"].split(":")[0]
        counts[feed] += 1
        q = info["quote"]
        if feed == "epl":
            assert len(set(info["teams"])) == 2 and len(set(info["markets"])) == 3
            assert all(
                0 < b <= x <= a < 1
                for x, b, a in zip(q, info["bids"], info["asks"], strict=True)
            )
            p = q[0] / (q[0] + q[1] + q[2])
        else:
            assert 0.02 <= q <= 0.98 and 0 < info["bid"] <= q <= info["ask"] < 1
            assert info["volume24h"] >= 100
            p = q
        assert row["p"] == row["p0"] == pytest.approx(p, abs=1e-14, rel=0)
    assert counts == {"epl": 10, "polymarket": 12}
