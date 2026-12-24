"""從 Git 歷史核對開放時外確認使用的版本。無須任何隔離資料。"""

import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

from qimen_lab.data.common import ROOT
from qimen_lab.research.custody import STAGES
from qimen_lab.vault import ensure


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def verify(stage):
    frozen = f"configs/{stage}_oot_freeze.json"
    fst = (ROOT / frozen).read_bytes()
    data = json.loads(fst)
    expected = STAGES[stage][1]
    ensure(
        data["phase"] == stage and set(data["datasets"]) == set(expected), "來源不完整"
    )
    versions = set()
    total = 0
    for name in expected:
        claim = json.loads((ROOT / f"state/oot_{stage}_{name}.json").read_bytes())
        pred = json.loads((ROOT / f"state/oot_{stage}_{name}_pred.json").read_bytes())
        summary = json.loads((ROOT / f"reports/{stage}/{name}_oot.json").read_bytes())
        ensure(claim["source"] == pred["source"] == name, "申領來源不符")
        versions.add(claim["git_sha"])
        ensure(
            claim["freeze_sha256"]
            == pred["freeze_sha256"]
            == summary["freeze_sha256"]
            == sha(fst),
            "時外保管摘要不一致",
        )
        ensure(
            pred["prediction_sha256"] == summary["prediction_sha256"],
            "盲推論與評分摘要不同",
        )
        ensure(
            sha((ROOT / data["datasets"][name]["model"]).read_bytes())
            == data["files"][data["datasets"][name]["model"]],
            "權重異動",
        )
        total += len(summary["models"]) + len(summary["rules"])
        src = json.loads((ROOT / f"data/discovery/manifests/{name}.json").read_bytes())[
            "parts"
        ]["oot"]
        ensure(
            claim["data_sha256"] == src["sha256"] and claim["rows"] == src["rows"],
            "已封裝來源不符",
        )
        ensure(
            pred["n"]
            == summary["baseline"]["n"]
            == src["rows"] * (2 if name == "quake" else 1),
            "評分分母不符",
        )
        ensure(summary["permutations"] == 1000, "負控制次數有誤")
    ensure(
        len(versions) == 1 and total == data["family_size"], "模型版本或校正分母變動"
    )
    head = versions.pop()
    ensure(
        re.fullmatch(r"[0-9a-f]{40}", head)
        and re.fullmatch(r"[0-9a-f]{40}", data["train_git_sha"]),
        "無效版本",
    )
    git("merge-base", "--is-ancestor", data["train_git_sha"], head)
    git("merge-base", "--is-ancestor", head, "HEAD")
    ensure(git("show", head + ":" + frozen) == fst, "申領版本中沒有相同凍結清單")
    for name, signature in data["files"].items():
        path = Path(name)
        ensure(
            not path.is_absolute()
            and ".." not in path.parts
            and path.parts[0]
            in (
                "scripts",
                "src",
                "reports",
                "models",
                "configs",
                "experiments",
                "package-lock.json",
                "package.json",
                "pyproject.toml",
            ),
            "凍結項目不在研究版本內",
        )
        ensure(sha(git("show", head + ":" + name)) == signature, "歷史版本內摘要不符")
    return dict(
        version=head, files=len(data["files"]), sources=len(expected), contrasts=total
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("stage", choices=STAGES)
    print(json.dumps(verify(parser.parse_args().stage), ensure_ascii=False))
