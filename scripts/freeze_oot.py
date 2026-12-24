"""凍結某一研究階段的開放區模型。此命令完全不讀隔離區。"""

import argparse
import subprocess

from qimen_lab.data.splits import ROOT
from qimen_lab.ledger import read_events
from qimen_lab.research.custody import (
    STAGES,
    guard_stage,
    head,
    manifest,
    read_json,
    require_pushed,
)
from qimen_lab.research.evaluation import with_adjustment
from qimen_lab.research.execution import oof_path
from qimen_lab.research.sparse import PLAN
from qimen_lab.vault import ensure, sha256, write_once


def freeze(stage):
    require_pushed()
    guard_stage(stage)
    names = STAGES[stage][1]
    plan = read_json(ROOT / f"configs/{stage}_trials.json")
    ensure(not manifest(stage).exists(), "已凍結")
    folder = ROOT / f"reports/{stage}"
    all_reports = {name: read_json(folder / f"{name}_oof.json") for name in names}
    tests = with_adjustment(all_reports)
    ledger = read_events(ROOT / "experiments/forking_paths_ledger.jsonl")
    ids = {e["exp_id"]: e["event"] for e in ledger}
    datasets = {}
    threshold = PLAN["validation"]["min_bss_gain"]
    for name, r in all_reports.items():
        spec = plan[name]
        prefix = ("G2A" if stage == "natal" else "G2B") + "-M-" + name + "-"
        ensure(
            all(ids.get(prefix + k) == "register" for k in spec["trials"]),
            "缺登記或已結案",
        )
        ensure(
            set(r["models"]) == {k for k in spec["trials"] if not k.startswith("UNIT-")}
            and set(r["rules"]) == {k for v in spec["units"].values() for k in v},
            "核對分母失敗",
        )
        inner = read_json(folder / f"{name}_inner.json")
        w = ROOT / f"models/{stage}/{name}.json"
        model = read_json(w)
        ensure(
            sha256(w) == inner["model_sha256"]
            and sha256(oof_path(name)) == inner["oof_sha256"],
            "模型或折外檔案不符",
        )
        ensure(
            len(inner["folds"]) == 4
            and all(
                len(m["folds"]) == 3
                for fold in inner["folds"]
                for m in fold["inner"].values()
            ),
            "巢狀驗證窗不足",
        )
        ensure(
            r["permutations"] == 1000 and model["choice"] == inner["choice"],
            "置換或選擇不符",
        )
        streak = 0
        attempts = []
        for var in spec["candidates"]:
            ensure(streak < 5, "已達停損上限")
            s = r["models"]["R2-" + var]
            ok = s["pass"] and s["bss"] >= threshold
            streak = 0 if ok else streak + 1
            attempts.append({"tag": var, "qualifies": bool(ok), "stale": streak})
        eligible = [
            k
            for k in ("R2-KO", "R2-nested", "R3-sky")
            if r["models"][k]["pass"] and r["models"][k]["bss"] >= threshold
        ]
        selected = (
            max(eligible, key=lambda k: r["models"][k]["bss"]) if eligible else "T0"
        )
        datasets[name] = {
            "n": r["baseline"]["n"],
            "model": str(w.relative_to(ROOT)),
            "inner_choice": model["choice"],
            "deploy_before_fusion": selected,
            "trials": attempts,
            "search_closed": "達五次界限" if streak == 5 else "預登記方案已用盡",
        }
    tracked = (
        subprocess.check_output(["git", "ls-files", "-z"], cwd=ROOT)
        .decode()
        .strip("\0")
        .split("\0")
    )
    files = {
        name: sha256(ROOT / name)
        for name in tracked
        if name.startswith(
            ("configs/", "src/qimen_lab/", "experiments/", "models/", "scripts/")
        )
        or name.startswith(f"reports/{stage}/")
        or name in ("package.json", "package-lock.json", "pyproject.toml")
    }
    write_once(
        manifest(stage),
        {
            "phase": stage,
            "train_git_sha": head(),
            "family_size": tests,
            "datasets": datasets,
            "files": files,
        },
    )
    print(stage, "已凍結", len(datasets), "項來源", tests, "項對比")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("stage", choices=STAGES)
    freeze(p.parse_args().stage)
