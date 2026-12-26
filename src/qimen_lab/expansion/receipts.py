"""從 Git 及不含逐人紀錄的公開證據重核開放區時外評估。"""

import hashlib
import re
import subprocess

from ..data.common import ROOT
from ..research.custody import read_json
from ..vault import ensure, sha256
from .custody import ROOTS, ticket
from .execution import check, output, read
from .partition import MANIFEST, active, metadata
from .protocol import FREEZE, count, registered, total


def _git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def verify_history(revision, freeze):
    base = freeze["train_git_sha"]
    ensure(
        all(re.fullmatch(r"[0-9a-f]{40}", k) for k in (base, revision)),
        "版本格式不正確",
    )
    _git("merge-base", "--is-ancestor", base, revision)
    _git("merge-base", "--is-ancestor", revision, "HEAD")
    ensure(
        _git("show", f"{revision}:{FREEZE.relative_to(ROOT)}") == FREEZE.read_bytes(),
        "預鎖與申領版本不吻合",
    )
    allowed = set(
        _git("ls-tree", "-r", "--name-only", "-z", base, "--", *ROOTS)
        .decode()
        .split("\0")
    ) - {""}
    ensure(allowed == set(freeze["files"]), "預鎖檔案名冊有變")
    for k, expected in freeze["files"].items():
        ensure(
            hashlib.sha256(_git("show", f"{revision}:{k}")).hexdigest() == expected,
            "申領時程式與預鎖不同",
        )


def verify(*, history=True):
    m = metadata()
    lock = read_json(FREEZE)
    digest = sha256(FREEZE)
    ensure(
        set(lock["datasets"]) == set(active())
        and lock["family_size"] == total()
        and sha256(MANIFEST) == lock["manifest_sha256"]
        and set(lock["excluded"]) == set(registered()) - set(active()),
        "預鎖來源不完整",
    )
    claims = set()
    tested = n_oof = n_oot = 0
    for name in active():
        meta = m["datasets"][name]["parts"]["oot"]
        claim = read_json(ticket(name, "oot"))
        pred = read_json(ticket(name, "oot", True))
        rec = read(output(name, "oot"))
        model, dev = check(name, code=False)
        claims.add(claim["git_sha"])
        ensure(
            all(pred[k] == v for k, v in claim.items())
            and pred["predicted_utc"] >= claim["utc"]
            and claim["source"] == rec["source"] == name
            and claim["part"] == "oot",
            "申領與推論對位失敗",
        )
        ensure(
            claim["data_sha256"] == meta["sha256"]
            and meta["rows"] == claim["rows"] == rec["n"] == rec["baseline"]["n"]
            and rec["freeze_sha256"] == digest == claim["freeze_sha256"]
            and rec["prediction_sha256"] == pred["prediction_sha256"],
            "申領摘要、預測承諾或分母有變",
        )
        ensure(
            meta["first"] == rec["first"] > model["last_block"]
            and meta["last"] == rec["last"]
            and set(rec["models"]) == set(dev["models"])
            and set(rec["rules"]) == set(dev["rules"]),
            "時外曆期或名冊有誤",
        )
        ensure(
            dev["program"] == lock["program"]
            and rec["permutations"] == dev["permutations"] == 1000
            and rec["model_sha256"]
            == dev["model_sha256"]
            == lock["files"][lock["datasets"][name]["model"]]
            and sha256(output(name, "oof"))
            == lock["files"][lock["datasets"][name]["oof"]],
            "時外權重或負控制不符",
        )
        n_oof += dev["n"]
        n_oot += rec["n"]
        tested += count(registered()[name])
    ensure(len(claims) == 1, "申領版本不一致")
    revision = claims.pop()
    if history:
        verify_history(revision, lock)
    return dict(
        tasks=len(active()),
        revision=revision,
        estimable=tested,
        reserved=total() - tested,
        oof=n_oof,
        oot=n_oot,
        freeze_sha256=digest,
    )
