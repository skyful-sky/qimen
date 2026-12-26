"""G2-C 公開證據與固定檔案。從輸入提交列舉路徑，不依外部清單開檔。"""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

from .gates import REPORTS, first_stage_evidence, model_stage_evidence
from .ledger import read_events
from .vault import CLAIM, FILES, FROZEN, RECEIPT, ensure, sha256

STATE = Path("state/PROJECT_STATE.json")
LEDGER = "experiments/forking_paths_ledger.jsonl"
CUSTODY = "data/vault_sealed/manifest_sha256.json"
BASIC = {
    ".gitattributes",
    ".gitignore",
    "AGENTS.md",
    "package.json",
    "package-lock.json",
    "pyproject.toml",
    CUSTODY,
}
SCOPES = (
    "configs/",
    "experiments/",
    "models/",
    "scripts/",
    "src/",
    "tests/",
    "reports/",
    "state/oot_",
    "state/domains_oot/",
    "data/discovery/",
    "data/features/",
    "data/oof/",
    "data/telemetry/",
)
PRIOR = ("G0", "G1", "G2-A", "G2-B")


def require_pending(root: Path, s: dict, *, require_hold: bool = True):
    """未取得任何第 5 階段憑證。驗收與解除暫停為兩件事。"""
    ensure(
        s["stage"] == "Stage 4"
        and s["substage"] == "Stage 4.5"
        and s.get("unseal_hold") is require_hold
        and (not require_hold or s.get("stop_after") == "G2-C")
        and s.get("vault_materialized") is True
        and s.get("vault_sealed") is True
        and type(s.get("unseal_count")) is int
        and s["unseal_count"] == 0
        and s.get("active_hypotheses") == [],
        "階段、申領次數、保管設定或實驗狀態有誤",
    )
    for name in (
        CLAIM,
        RECEIPT,
        "reports/terminal",
        "state/gate3_predictions.json",
        "state/domains_confirmation",
    ):
        p = root / name
        ensure(not p.is_symlink() and not p.exists(), "已有終期憑證或輸出")
    ensure(not any((root / "state").glob("final_*.json")), "已有終期申領")


def in_scope(name: str) -> bool:
    p = Path(name)
    return (
        not p.is_absolute()
        and name == p.as_posix()
        and ".." not in p.parts
        and p.name not in FILES
        and p != FROZEN
        and (name in BASIC or name.startswith(SCOPES))
        and not name.startswith("reports/terminal/")
        and name != RECEIPT.as_posix()
    )


def public_file(root: Path, name: str) -> Path:
    ensure(in_scope(name), "檔案不在公開固定範圍")
    p = root / name
    ensure(
        p.resolve() == root.resolve() / name
        and p.is_file()
        and p.stat().st_nlink == 1
        and p.stat().st_size < 10_000_000,
        "凍結檔案有連結、缺失或超限",
    )
    return p


def inventory(root: Path, revision: str) -> dict[str, str]:
    """從 Git 索引核對增刪，再按原始提交逐一比對檔案內容與 SHA-256。"""

    def git(*args):
        return subprocess.check_output(["git", *args], cwd=root)

    ensure(re.fullmatch("[0-9a-f]{40}", revision), "輸入提交格式有誤")
    git("merge-base", "--is-ancestor", revision, "HEAD")
    tree = {}
    for row in git("ls-tree", "-rz", revision).split(b"\0"):
        if not row:
            continue
        meta, raw = row.split(b"\t", 1)
        name = raw.decode()
        if in_scope(name):
            mode, kind, oid = meta.split()
            ensure(kind == b"blob" and mode in (b"100644", b"100755"), "輸入提交含連結")
            tree[name] = oid
    tracked = {n for n in git("ls-files", "-z").decode().split("\0") if in_scope(n)}
    ensure(set(tree) == tracked and BASIC <= tracked, "固定範圍有增刪")
    paths = {k: public_file(root, k) for k in tree}
    # Git 物件編號供版本比對。凍結摘要一律另算 SHA-256。
    objects = git("hash-object", "--no-filters", "--", *paths).splitlines()
    ensure(objects == list(tree.values()), "現有輸入與指定提交不一致")
    return {k: sha256(p) for k, p in paths.items()}


def route_files(files: dict) -> dict[str, list[str]]:
    """同一任務的多條路線共用序列化容器。整份檔案一起固定。"""
    base = sorted(
        k for k in files if k.startswith(("models/natal/", "models/dynamic/"))
    )
    life = sorted(k for k in files if k.startswith("models/expansion/"))
    stack = sorted(k for k in files if k.startswith("models/fusion/"))
    ensure((len(base), len(life), len(stack)) == (9, 30, 9), "任務模型數有誤")
    classical = [
        "configs/school_params.yaml",
        "configs/dynamic_schools.yaml",
        "configs/natal_rules.json",
        "configs/dynamic_rules.json",
        "configs/tianji_conditions.json",
        "configs/domain_rules.json",
        "configs/domain_polarities.json",
        "src/qimen_lab/natal/domain_rules.py",
    ]
    routes = {
        "T0": base
        + life
        + ["src/qimen_lab/research/baseline.py", "src/qimen_lab/expansion/baseline.py"],
        "R1": classical,
        "R2": base
        + life
        + classical
        + ["src/qimen_lab/research/sparse.py", "src/qimen_lab/expansion/learning.py"],
        "R3": base
        + life
        + ["src/qimen_lab/research/astronomy.py", "src/qimen_lab/research/models.py"],
        "R4": stack
        + life
        + [
            "configs/interaction_rules.json",
            "configs/fusion_plan.json",
            "configs/production_routes.json",
            "configs/domain_production.json",
            "src/qimen_lab/fusion/stack.py",
        ],
    }
    indexed = set().union(*routes.values())
    ensure(
        indexed <= files.keys()
        and all(k in indexed for k in files if k.startswith("models/")),
        "路線或模型容器未完整鎖定",
    )
    return {k: sorted(v) for k, v in routes.items()}


def ledger_totals(root: Path) -> dict:
    rows = read_events(root / LEDGER)
    opened = {r["exp_id"] for r in rows if r["event"] == "register"}
    closed = {r["exp_id"] for r in rows if r["event"] == "close" and r["decision"]}
    ensure(
        opened == closed and len(rows) == len(opened) * 2 and opened, "實驗尚未全數結案"
    )
    return {
        "registered": len(opened),
        "closed": len(closed),
        "domain_batches": sum(
            r["track"] == "G45-Eval" and r["event"] == "register" for r in rows
        ),
    }


def evidence(root: Path, s: dict) -> dict:
    """只使用可公開的摘要及版本檔案。複本不需競賽檔或個人面板。"""

    def read(name):
        return json.loads(public_file(root, name).read_bytes())

    def report(name):
        return read(f"reports/expansion/{name}.json")

    g = s["gates"]["G2-C"]
    e = g["expansion"]
    ensure(
        all(
            s["gates"][k]["status"] == "passed" and k in s["pushed_gates"]
            for k in PRIOR
        )
        and first_stage_evidence(root, s)
        and all(model_stage_evidence(root, s, k) for k in ("G2-A", "G2-B"))
        and e["status"] == "passed"
        and e["contest_material_read"] is False,
        "先前關卡證據不足",
    )
    for name in [REPORTS[k] for k in (*PRIOR, "G2-C")] + [
        "stage4_5_domain_and_stem_bridge.md",
        "expansion/audit_tables.md",
    ]:
        ensure(public_file(root, "reports/" + name).stat().st_size > 0, "缺少報告")
    ledger = ledger_totals(root)
    ensure(
        ledger["registered"] == g["ledger_registered"] == g["ledger_closed"]
        and ledger["domain_batches"] == e["study_batches"],
        "研究批次數不符",
    )
    fusion = read("reports/fusion/checks.json")
    routing = read("configs/production_routes.json")
    ensure(
        set(fusion) == set(routing) == set(g["deploy"])
        and len(fusion) == 9
        and sum(a["n"] for a in fusion.values()) == g["oof_rows"]
        and sha256(root / "configs/interaction_rules.json") == g["proposal_sha256"],
        "融合分母或殘差條件有誤",
    )
    units = models = 0
    for name, check in fusion.items():
        rec = read(f"reports/fusion/{name}.json")
        ensure(
            rec["baseline"]["n"] == check["n"]
            and check["max_error"] < 1e-10
            and check["checks"] > 0
            and rec["permutations"] == 1000
            and rec["model_sha256"]
            == routing[name]["sha256"]
            == sha256(root / f"models/fusion/{name}.json")
            and routing[name]["route"] == g["deploy"][name],
            "融合重建或部署有誤",
        )
        models += len(rec["models"])
        units += len(rec["rules"])
    ensure(
        units == g["candidates"] and models + units == g["family_size"],
        "融合檢定數有誤",
    )
    clock = report("domain_clock")
    stem, mapping = report("stem_coverage"), report("open_mapping")
    ensure(
        clock["charts"] == e["charts"]
        and clock["scalar_verified"] == e["scalar_checks"]
        and len(read("configs/domain_rules.json")["rules"])
        == clock["rules"]
        == e["ziwei"] + e["bazi"]
        and stem["total"]["strict"] == stem["total"]["n"] == e["stem_complete"]
        and stem["blocked"] == stem["prohibited"] == e["guard_blocked"]
        and e["template_coverage"] == report("transfer_templates")["total"]
        and e["discovery_coverage"]
        == {k: mapping[k] for k in ("primary", "when", "which", "status")},
        "排盤或語義稽核不同",
    )
    r, proof = report("results"), report("independent")
    ensure(
        r["freeze_sha256"]
        == sha256(root / "configs/domains_oot_freeze.json")
        == e["oot_lock_sha256"]
        and r["revision"] == e["oot_revision"]
        and r["permutations"] == 1000
        and r["task_count"] == len(r["tasks"]) == e["eligible_tasks"] == e["oot_claims"]
        and r["oof"] == e["oof_task_rows"]
        and r["oot"] == e["oot_task_rows"]
        and r["splits"] == e["splits"]
        and sorted(r["missing"]) == sorted(e["excluded"])
        and r["estimable"] + r["reserved"] == r["denominator"] == e["planned_family"]
        and r["reserved"] == g["terminal_reserved"]
        and read("configs/domain_production.json")
        == e["deploy"]
        == {k: v["deploy"] for k, v in r["tasks"].items()}
        and sum(v["trials"] for v in r["tasks"].values()) == e["search_total"]
        and all(
            v["trials"] <= 5 and v["stopped"] == (v["consecutive_misses"] == 5)
            for v in r["tasks"].values()
        ),
        "多領域模型或時外摘要有變",
    )
    ensure(
        proof["receipt"]
        == dict(
            tasks=r["task_count"],
            **{
                k: r[k]
                for k in (
                    "oof",
                    "oot",
                    "estimable",
                    "reserved",
                    "revision",
                    "freeze_sha256",
                )
            },
        )
        and proof["independent"]
        == [
            {
                "partition": k,
                "measured": r["estimable"],
                "reserved": r["reserved"],
                "models": r["splits"][k]["models"]["n"],
                "rules": r["splits"][k]["rules"]["n"],
            }
            for k in ("oof", "oot")
        ],
        "獨立統計核算有誤",
    )
    plan = read("configs/terminal_plan.json")
    shapes, rehearsal = report("terminal_checks"), report("transfer_rehearsal")
    ensure(
        shapes["tested"] == g["open_preflight"]
        and shapes["reserve"] == r["reserved"]
        and shapes["total"]
        == plan["terminal_tests"]
        == shapes["tested"] + shapes["reserve"]
        == g["family_size"]
        + sum(s["gates"][k]["family_size"] for k in ("G2-A", "G2-B"))
        + r["denominator"]
        and plan["mcq_tests"]
        == (len(plan["models"]) - 1) * len(plan["strata"])
        == g["mcq_comparisons"]
        and plan["mcq_tests"] + plan["terminal_tests"] == g["terminal_family"]
        and plan["permutations"] == 1000
        and rehearsal["series"] == len(plan["models"])
        and all(rehearsal[k] == v for k, v in e["transfer_check"].items()),
        "預定比較名冊或介面有誤",
    )
    return {
        "ledger": ledger,
        "fusion": {"models": models, "rules": units, "oof": g["oof_rows"]},
        "expansion": proof["receipt"],
        "terminal_comparisons": g["terminal_family"],
        "terminal_open": plan["terminal_tests"],
        "terminal_mcq": plan["mcq_tests"],
    }


def manifest(root: Path, s: dict, revision: str) -> dict:
    files = inventory(root, revision)
    mandatory = {
        LEDGER,
        CUSTODY,
        "configs/terminal_plan.json",
        "configs/domain_bridge.json",
        "scripts/unseal_vault_once.py",
        "src/qimen_lab/frozen_eval.py",
        "src/qimen_lab/vault.py",
        "src/qimen_lab/bridge.py",
        "src/qimen_lab/option_filter.py",
        "src/qimen_lab/semantics.py",
    }
    ensure(mandatory <= files.keys(), "缺少固定程式或參數")
    return dict(
        schema=1,
        gate="G2-C",
        algorithm="SHA-256",
        input_git_sha=revision,
        files=files,
        routes=route_files(files),
        **evidence(root, s),
    )


def verify(root: Path, *, require_hold: bool = True) -> dict:
    s = json.loads((root / STATE).read_bytes())
    require_pending(root, s, require_hold=require_hold)
    g = s["gates"]["G2-C"]
    p = root / FROZEN
    ensure(
        p.resolve() == root.resolve() / FROZEN
        and p.is_file()
        and p.stat().st_nlink == 1
        and g["status"] == "passed"
        and sha256(p) == s["frozen_sha256"] == g["frozen_sha256"],
        "G2-C 清單或狀態摘要有誤",
    )
    m = json.loads(p.read_bytes())
    ensure(
        g["input_git_sha"] == m["input_git_sha"]
        and g["frozen_files"] == len(m["files"])
        and manifest(root, s, m["input_git_sha"]) == m,
        "凍結內容與輸入提交不符",
    )
    return m
