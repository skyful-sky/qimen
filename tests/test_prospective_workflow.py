"""工作流只讀文字與本機離線入口，不發出網路或觸發 GitHub 作業。"""

import json
import subprocess
import sys

import yaml

from qimen_lab.prospective.core import PLAN_DIGEST, ROOT, preflight
from qimen_lab.prospective.ledger import implementation


def test_one_linux_batch_no_other_triggers():
    path = ROOT / ".github/workflows/prospective_oracle.yml"
    assert [p for p in path.parent.iterdir() if p.is_file()] == [path]
    w = yaml.safe_load(path.read_text())
    assert w["on"] == {
        "schedule": [{"cron": "37 2 * * 2,5"}],
        "workflow_dispatch": None,
    }
    assert w["permissions"] == {"contents": "write"}
    assert w["concurrency"] == {
        "group": "prospective-oracle",
        "cancel-in-progress": True,
    }
    (job,) = w["jobs"].values()
    assert job["if"] == "github.ref == 'refs/heads/main'"
    assert job["runs-on"] == "ubuntu-latest" and job["timeout-minutes"] == 5
    assert "strategy" not in job and "services" not in job
    checkout, setup = [s for s in job["steps"] if "uses" in s]
    assert checkout["uses"] == "actions/checkout@v4" and checkout["with"] == {
        "fetch-depth": 0
    }
    assert setup["uses"] == "actions/setup-python@v5"
    dep = "requirements-prospective.txt"
    assert setup["with"] == {
        "cache": "pip",
        "cache-dependency-path": dep,
        "python-version": "3.12",
    }
    assert not [
        line
        for line in (ROOT / dep).read_text().splitlines()
        if line.strip() and not line.startswith("#")
    ]
    commands = [s["run"] for s in job["steps"] if "run" in s]
    for script in commands:
        subprocess.run(["bash", "-n"], input=script, text=True, check=True)
    pip, generate, commit = commands
    assert "--no-index" in pip and "--only-binary=:all:" in pip
    assert (
        "--write" in generate and "--verify" in generate and "timeout 60 " in generate
    )
    assert "[skip ci]" in commit and "--diff-filter=A" in commit
    assert "git push origin HEAD:main" in commit and "--force" not in commit
    assert "exit 0" in commit and "git add --" in commit
    assert "secrets." not in path.read_text() and "lfs" not in path.read_text().lower()


def test_no_third_party_dependency_and_locked_implementation(tmp_path):
    gate = preflight()
    assert (
        gate["protocol_sha256"] == PLAN_DIGEST
        and gate["cli_sha256"] == implementation()
    )
    result = subprocess.run(
        [
            sys.executable,
            "-I",
            "-S",
            "-B",
            str(ROOT / "scripts/prospective_predict_and_score.py"),
            "--verify",
        ],
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    summary = json.loads(result.stdout)
    assert summary["寫入"] is False and summary["模式"] == "verify"
    if gate.get("status") == "passed":
        assert gate["first_batch"]["new"] > 0 and summary["批數"] >= 1
        assert (
            ROOT / "predictions/prospective" / gate["first_batch"]["name"]
        ).is_file()
