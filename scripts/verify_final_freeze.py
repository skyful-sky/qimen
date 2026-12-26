"""在完整 Git 複本重算 G2-C 證據。無須受限原始資料、時外個人表或競賽檔。"""

import argparse
import json

from audit_repository import audit
from render_domain_tables import render
from verify_domain_results import verify as check_expansion
from verify_oot_receipts import verify as check_history
from verify_rule_ledger import verify as check_rules

from qimen_lab.data.common import ROOT
from qimen_lab.final_freeze import STATE, evidence, require_pending, verify
from qimen_lab.research.custody import read_json
from qimen_lab.vault import FROZEN, ensure, sha256


def audit_public():
    status = audit()
    ensure(
        not status["active"] and not status["workflows"], "實驗未結案或工作流程已存在"
    )
    for section in ("natal", "dynamic"):
        check_history(section)
        check_rules(section)
    report = ROOT / "reports/expansion"
    ensure(
        check_expansion() == read_json(report / "independent.json")
        and render() == (report / "audit_tables.md").read_text(),
        "統計摘要或附表有誤",
    )
    return status


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--pre-freeze", action="store_true", help="僅核驗尚未建立清單時的公開證據"
    )
    pre = parser.parse_args().pre_freeze
    s = read_json(ROOT / STATE)
    require_pending(ROOT, s)
    path = ROOT / FROZEN
    if pre:
        ensure(
            not path.exists() and s["gates"]["G2-C"]["status"] == "pending", "已經凍結"
        )
        m = evidence(ROOT, s)
    else:
        m = verify(ROOT)
    status = audit_public()
    ensure(status["registered"] == m["ledger"]["registered"], "批數不符")
    print(
        json.dumps(
            {
                "repository": status,
                "input_git_sha": m.get("input_git_sha"),
                "frozen_sha256": None if pre else sha256(path),
                "files": len(m.get("files", {})),
                "terminal_comparisons": m["terminal_comparisons"],
                "unseal_hold": s["unseal_hold"],
                "unseal_count": s["unseal_count"],
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
